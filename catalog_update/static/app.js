const form = document.querySelector('#discover-form');
const discoverButton = document.querySelector('#discover');
const importButton = document.querySelector('#import');
const connection = document.querySelector('#connection');
const activity = document.querySelector('#activity');
const summary = document.querySelector('#summary');
const list = document.querySelector('#movies');

let configuration = { read_configured: false, write_configured: false };
let preview;
let busy = false;
const movieViews = new Map();

function node(tag, content, className) {
  const item = document.createElement(tag);
  if (content) item.textContent = content;
  if (className) item.className = className;
  return item;
}

function link(label, url) {
  const item = node('a', label);
  item.href = url;
  item.target = '_blank';
  item.rel = 'noreferrer';
  return item;
}

function setActivity(message, error = false) {
  activity.textContent = message;
  activity.classList.toggle('error', error);
}

function syncControls() {
  discoverButton.disabled = busy || !configuration.read_configured;
  const total = preview?.movies.length ?? 0;
  const pending = [...movieViews.values()].some(view => !view.visible);
  importButton.hidden = total === 0;
  importButton.disabled = busy || !configuration.write_configured || !pending;
  importButton.textContent = pending ? `Import ${total} ${total === 1 ? 'movie' : 'movies'}` : 'Import complete';
  for (const view of movieViews.values()) {
    view.verify.hidden = !view.visible;
    view.verify.disabled = busy;
  }
}

async function request(path, payload) {
  const response = await fetch(path, payload === undefined ? undefined : {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Catalog-Update': 'local' },
    body: JSON.stringify(payload),
  });
  const result = await response.json();
  if (!response.ok) {
    throw new Error(typeof result.detail === 'string' ? result.detail : 'Check the entered values and try again.');
  }
  return result;
}

async function run(message, action) {
  if (busy) return;
  busy = true;
  syncControls();
  setActivity(message);
  try {
    await action();
  } catch (error) {
    setActivity(error.message, true);
  } finally {
    busy = false;
    syncControls();
  }
}

function renderMovies(movies) {
  for (const movie of movies) {
    const item = node('li');
    const info = node('p', `${movie.release_year} · ${movie.movie_id} · ${movie.embedding_dimensions} dimensions`, 'movie-meta muted');
    const details = node('details');
    details.append(node('summary', 'Read the plot'), node('p', movie.plot, 'plot'));
    const attribution = node('p', undefined, 'attribution');
    attribution.append('Plot adapted from ', link('English Wikipedia contributors', movie.source_url),
      ' under ', link(movie.provenance.plot_license, movie.provenance.plot_license_url), '. ', movie.provenance.plot_changes);
    const status = node('p', 'Ready to import', 'movie-status');
    const verify = node('button', 'Verify in plot search', 'secondary');
    verify.type = 'button';
    const matches = node('ol', undefined, 'ranked-results');
    matches.hidden = true;
    verify.addEventListener('click', () => verifyMovie(movie, matches));
    item.append(node('h3', movie.title), info, details, attribution, status, verify, matches);
    movieViews.set(movie.movie_id, { status, verify, visible: false });
    list.append(item);
  }
}

function verifyMovie(movie, matches) {
  return run(`Searching with the plot embedding for ${movie.title}…`, async () => {
    const result = await request('/api/verify', { preview_id: preview.preview_id, movie_id: movie.movie_id });
    setActivity(result.rank === null ?
      `${movie.title} is in Supabase and did not appear in the top five search results.` :
      `${movie.title} is in Supabase and ranked #${result.rank} in plot search.`);
    matches.replaceChildren(...result.top_matches.map(result => node('li', `${result.title} (${result.movie_id})`)));
    matches.hidden = result.top_matches.length === 0;
  });
}

form.addEventListener('submit', event => {
  event.preventDefault();
  preview = undefined;
  movieViews.clear();
  list.replaceChildren();
  summary.textContent = '';
  const inputs = new FormData(form);
  run('Checking Wikidata and Supabase. Generating plot embeddings may take a minute…', async () => {
    preview = await request('/api/discover', { days: Number(inputs.get('days')) });
    summary.textContent = `${preview.start} to ${preview.end} · ${preview.discovered} discovered · ${preview.already_in_database} already in Supabase`;
    renderMovies(preview.movies);
    setActivity(preview.movies.length === 0 ? 'No new movies with usable plots were found in this run.' :
      `${preview.movies.length} ${preview.movies.length === 1 ? 'movie is' : 'movies are'} ready. Review the preview before importing.`);
  });
});

importButton.addEventListener('click', () => run('Writing to Supabase and checking the saved rows…', async () => {
  const result = await request('/api/import', { preview_id: preview.preview_id });
  let inserted = 0;
  for (const movie of result.movies) {
    const view = movieViews.get(movie.movie_id);
    if (movie.inserted) inserted++;
    view.visible = movie.visible;
    if (!movie.visible) view.status.textContent = 'Could not confirm this row in Supabase';
    else view.status.textContent = movie.inserted ? 'Imported and found in Supabase' : 'Already in Supabase';
  }
  const visible = result.movies.filter(movie => movie.visible).length;
  setActivity(`${inserted} added in this request. ${visible} of ${result.movies.length} visible in Supabase.`, visible !== result.movies.length);
}));

request('/api/status').then(result => {
  configuration = result;
  connection.textContent = !result.read_configured ? 'Supabase read settings are missing.' :
    result.write_configured ? 'Supabase read and write settings are configured.' : 'Read settings configured. Add a write key to import.';
  syncControls();
}).catch(error => {
  connection.textContent = 'Could not load configuration.';
  setActivity(error.message, true);
});
