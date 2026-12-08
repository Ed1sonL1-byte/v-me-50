import { useId } from "react";
import "./reranking-option.css";

interface Props {
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
}

export function RerankingOption({ checked, onChange, disabled = false }: Props) {
  const descriptionId = useId();

  return (
    <label className="qwen-reranking-option">
      <input
        type="checkbox"
        aria-label="Use Qwen reranking"
        aria-describedby={descriptionId}
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
        disabled={disabled}
      />
      <span className="qwen-reranking-switch" aria-hidden="true" />
      <span>Use Qwen reranking</span>
      <span id={descriptionId} className="qwen-reranking-tooltip" role="tooltip">
        Re-ranks the BGE-M3 shortlist. May take longer, especially on first use.
      </span>
    </label>
  );
}
