import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { gateway, GatewayError } from "../api/gateway";
import type { ChatResponse } from "../api/contracts";
import { useMovieChat } from "../features/recommendations/useMovieChat";

const response: ChatResponse = {
  session_id: "b5fd8591-5801-44a5-b375-47ce147b585e",
  recommendations: [],
  message: "No supported match.",
  intent: {
    reference_title: null,
    reference_year: null,
    semantic_query: "Family reunion",
    hard_filters: { min_year: null, max_year: null, max_runtime_minutes: null, excluded_genres: [] },
    soft_preferences: { prefer: ["family"], avoid: [] },
    people: [],
  },
};

describe("recommendation experience", () => {
  it("shows clearly labelled sample records without calling recommendations", async () => {
    const recommend = vi.spyOn(gateway, "recommend");
    render(<App />);
    await userEvent.click(
      screen.getByRole("button", { name: "See a sample" }),
    );
    expect(
      screen.getByRole("heading", { name: "Naanu Nanna Kanasu" }),
    ).toBeVisible();
    expect(recommend).not.toHaveBeenCalled();
  });

  it("validates input, submits a request, and displays an evidence-limited empty result", async () => {
    const chat = vi
      .spyOn(gateway, "chat")
      .mockResolvedValue(response);
    render(<App />);
    expect(screen.getByRole("checkbox")).not.toBeChecked();
    expect(screen.getByRole("checkbox")).toHaveAttribute(
      "aria-describedby", screen.getByRole("tooltip", { hidden: true }).id,
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Find my movies" }),
    );
    expect(screen.getByRole("alert")).toHaveTextContent("3–1,000");
    expect(chat).not.toHaveBeenCalled();
    await userEvent.type(screen.getByRole("textbox"), "Family bonds");
    await userEvent.click(
      screen.getByRole("button", { name: "Find my movies" }),
    );
    expect(await screen.findByText("No supported match.")).toBeVisible();
    expect(chat).toHaveBeenCalledWith(
      expect.objectContaining({ message: "Family bonds", use_qwen_reranking: false }),
      expect.any(AbortSignal),
    );
  });

  it("clarifies an ambiguous reference by appending a year to the same raw query", async () => {
    const chat = vi
      .spyOn(gateway, "chat")
      .mockRejectedValueOnce(
        new GatewayError("Which movie did you have in mind?", 422, [
          { movie_id: "Q1", title: "Home", year: 2015 },
        ]),
      )
      .mockResolvedValueOnce(response);
    render(<App />);
    await userEvent.click(screen.getByRole("checkbox"));
    await userEvent.type(screen.getByRole("textbox"), "Like Home, more family");
    await userEvent.click(
      screen.getByRole("button", { name: "Find my movies" }),
    );
    await userEvent.click(
      await screen.findByRole("button", { name: "Home 2015" }),
    );
    expect(chat.mock.calls[1][0]).toMatchObject({
      message: "Like Home, more family\nThe reference movie is Home (2015).",
      use_qwen_reranking: true,
    });
  });

  it("cancels pending work and ignores its late response when resetting the chat", async () => {
    let resolve!: (value: ChatResponse) => void;
    const chat = vi.spyOn(gateway, "chat").mockReturnValue(
      new Promise((done) => {
        resolve = done;
      }),
    );
    const { result } = renderHook(useMovieChat);
    act(() => {
      result.current.send("Old request");
    });
    expect(result.current.pending).toBe(true);
    act(() => {
      result.current.reset();
    });
    expect(chat.mock.calls[0][1].aborted).toBe(true);
    await act(async () => {
      resolve(response);
    });
    expect(result.current.turns).toEqual([]);
    expect(result.current.useQwenReranking).toBe(false);
  });

  it("makes sign-in availability explicit instead of creating a fake session", async () => {
    render(<App />);
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(screen.getByRole("status")).toHaveTextContent(
      "Sign-in is not available yet.",
    );
  });

  it("sends opt-in on the first turn and lets users disable it for the next batch", async () => {
    const chat = vi.spyOn(gateway, "chat").mockResolvedValue(response);
    render(<App />);
    await userEvent.click(screen.getByRole("checkbox"));
    await userEvent.type(screen.getByRole("textbox"), "Family bonds");
    await userEvent.click(screen.getByRole("button", { name: "Find my movies" }));
    await screen.findByText("No supported match.");
    expect(chat.mock.calls[0][0].use_qwen_reranking).toBe(true);
    expect(screen.getByRole("checkbox")).toBeChecked();
    await userEvent.click(screen.getByRole("checkbox"));
    await userEvent.click(screen.getByRole("button", { name: "Show different movies" }));
    await waitFor(() => expect(chat).toHaveBeenCalledTimes(2));
    expect(chat.mock.calls[1][0]).toMatchObject({
      action: "next_batch", session_id: response.session_id, use_qwen_reranking: false,
    });
  });

  it("retries the same request ID and reranking mode", async () => {
    const chat = vi.spyOn(gateway, "chat")
      .mockRejectedValueOnce(new GatewayError("Unavailable", 503))
      .mockResolvedValueOnce(response);
    const { result } = renderHook(useMovieChat);
    act(() => result.current.setUseQwenReranking(true));
    act(() => result.current.send("Family bonds"));
    await waitFor(() => expect(result.current.turns.at(-1)?.status).toBe("error"));
    act(() => result.current.setUseQwenReranking(false));
    act(() => result.current.retry());
    await waitFor(() => expect(result.current.turns.at(-1)?.status).toBe("done"));
    expect(chat.mock.calls[1][0]).toEqual(chat.mock.calls[0][0]);
    expect(chat.mock.calls[1][0].use_qwen_reranking).toBe(true);
  });

});
