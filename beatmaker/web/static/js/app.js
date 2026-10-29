/**
 * Beatmaker Web Studio Application Controller
 */

document.addEventListener('DOMContentLoaded', () => {
  // Application State
  const state = {
    currentBeat: null,
    currentSlug: null,
    currentVersion: 1,
    availableVersions: [1],
    libraryBeats: [],
  };

  // DOM Elements
  const promptInput = document.getElementById('prompt-input');
  const barsSelect = document.getElementById('bars-select');
  const generateForm = document.getElementById('generate-form');
  const btnGenerate = document.getElementById('btn-generate');
  const generationSpinner = document.getElementById('generation-spinner');
  const spinnerStatus = document.getElementById('spinner-status');
  const studioCard = document.getElementById('studio-card');

  // Meta Elements
  const beatTitle = document.getElementById('beat-title');
  const genreBadge = document.getElementById('genre-badge');
  const beatBpm = document.getElementById('beat-bpm');
  const beatKey = document.getElementById('beat-key');
  const beatScale = document.getElementById('beat-scale');
  const beatBars = document.getElementById('beat-bars');
  const beatTracksCount = document.getElementById('beat-tracks-count');
  const versionPillsContainer = document.getElementById('version-pills');

  // Transport Elements
  const btnPlay = document.getElementById('btn-play');
  const playText = document.getElementById('play-text');
  const iconPlay = document.getElementById('icon-play');
  const iconPause = document.getElementById('icon-pause');
  const btnStop = document.getElementById('btn-stop');
  const btnLoop = document.getElementById('btn-loop');
  const masterVolume = document.getElementById('master-volume');

  // Action Elements
  const btnOpenFL = document.getElementById('btn-open-fl');
  const btnDownloadMidi = document.getElementById('btn-download-midi');
  const btnViewJson = document.getElementById('btn-view-json');
  const jsonModal = document.getElementById('json-modal');
  const jsonCode = document.getElementById('json-code');
  const btnCloseModal = document.getElementById('btn-close-modal');
  const btnCopyJson = document.getElementById('btn-copy-json');

  // Tweak Elements
  const tweakForm = document.getElementById('tweak-form');
  const tweakInput = document.getElementById('tweak-input');
  const btnTweak = document.getElementById('btn-tweak');

  // System Status & Library
  const flStatusBadge = document.getElementById('fl-status-badge');
  const apiStatusBadge = document.getElementById('api-status-badge');
  const libraryList = document.getElementById('library-list');
  const btnRefreshLibrary = document.getElementById('btn-refresh-library');
  const toastContainer = document.getElementById('toast-container');

  // Toast Helper
  function showToast(message, type = 'info') {
    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.textContent = message;
    toastContainer.appendChild(toast);
    setTimeout(() => {
      toast.style.opacity = '0';
      toast.style.transform = 'translateY(10px)';
      toast.style.transition = 'all 0.3s ease';
      setTimeout(() => toast.remove(), 300);
    }, 3500);
  }

  // 1. Fetch System Config
  async function loadSystemConfig() {
    try {
      const res = await fetch('/api/config');
      if (!res.ok) throw new Error('Failed to fetch config');
      const data = await res.json();

      if (data.fl_studio_detected) {
        flStatusBadge.className = 'badge badge-success';
        flStatusBadge.innerHTML = '<span class="status-dot"></span><span>FL Studio: Ready</span>';
        flStatusBadge.title = `Detected: ${data.fl_studio_path}`;
      } else {
        flStatusBadge.className = 'badge badge-dim';
        flStatusBadge.innerHTML = '<span class="status-dot"></span><span>FL Studio: Not found</span>';
        flStatusBadge.title = 'FL Studio executable not detected. Will fallback to folder reveal.';
      }

      if (data.has_api_key) {
        apiStatusBadge.className = 'badge badge-success';
        apiStatusBadge.innerHTML = '<span class="status-dot"></span><span>Gemini: Connected</span>';
      } else {
        apiStatusBadge.className = 'badge badge-dim';
        apiStatusBadge.innerHTML = '<span class="status-dot"></span><span>Gemini: Key Missing</span>';
      }
    } catch (err) {
      console.warn('Config fetch error:', err);
    }
  }

  // 2. Load Beat Library
  async function loadLibrary() {
    try {
      const res = await fetch('/api/beats');
      if (!res.ok) throw new Error('Failed to fetch library');
      const beats = await res.json();
      state.libraryBeats = beats;

      if (beats.length === 0) {
        libraryList.innerHTML = '<div class="empty-state">No saved beats yet. Create one above!</div>';
        return;
      }

      libraryList.innerHTML = '';
      beats.forEach(beat => {
        const item = document.createElement('div');
        item.className = 'library-item';
        if (state.currentSlug === beat.slug) item.classList.add('active');

        item.innerHTML = `
          <div class="lib-item-title">${beat.title}</div>
          <div class="lib-item-meta">
            <span>${beat.bpm || '—'} BPM</span>
            <span>${beat.genre || 'Beat'}</span>
            <span>v${beat.latest_version}</span>
          </div>
        `;

        item.addEventListener('click', () => {
          loadBeat(beat.slug, beat.latest_version);
        });

        libraryList.appendChild(item);
      });
    } catch (err) {
      console.error('Library fetch error:', err);
    }
  }

  // 3. Load Specific Beat into Studio
  async function loadBeat(slug, version) {
    try {
      showToast(`Loading ${slug} v${version}...`, 'info');
      const res = await fetch(`/api/beats/${slug}/${version}`);
      if (!res.ok) throw new Error('Beat not found');
      const beat = await res.json();

      state.currentBeat = beat;
      state.currentSlug = slug;
      state.currentVersion = version;

      // Find available versions from library
      const libEntry = state.libraryBeats.find(b => b.slug === slug);
      state.availableVersions = libEntry ? libEntry.versions : [version];

      displayBeat(beat);
      highlightActiveLibraryItem(slug);
    } catch (err) {
      showToast(`Error loading beat: ${err.message}`, 'error');
    }
  }

  // 4. Display Beat in UI
  function displayBeat(beat) {
    // Show studio card
    studioCard.classList.remove('hidden');

    // Update Meta
    beatTitle.textContent = beat.title || state.currentSlug;
    genreBadge.textContent = beat.genre || 'Beat';
    beatBpm.textContent = beat.bpm;
    beatKey.textContent = beat.key || 'C';
    beatScale.textContent = beat.scale || 'minor';
    beatBars.textContent = beat.bars;
    beatTracksCount.textContent = beat.tracks ? beat.tracks.length : 0;

    // Render Version Pills
    versionPillsContainer.innerHTML = '';
    state.availableVersions.forEach(v => {
      const pill = document.createElement('button');
      pill.className = 'version-pill';
      pill.textContent = `v${v}`;
      if (v === state.currentVersion) pill.classList.add('active');

      pill.addEventListener('click', () => {
        if (v !== state.currentVersion) {
          loadBeat(state.currentSlug, v);
        }
      });
      versionPillsContainer.appendChild(pill);
    });

    // Load into Audio Player & Visualizer
    window.beatPlayer.loadBeat(beat);
    window.beatVisualizer.render(beat);

    // Scroll smoothly to studio card
    studioCard.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  function highlightActiveLibraryItem(slug) {
    document.querySelectorAll('.library-item').forEach(el => {
      el.classList.remove('active');
    });
    const items = Array.from(document.querySelectorAll('.library-item'));
    const match = items.find(el => el.querySelector('.lib-item-title').textContent.toLowerCase().includes(slug.replace(/-/g, ' ')));
    if (match) match.classList.add('active');
  }

  // 5. Generate Beat Form Handler
  generateForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const prompt = promptInput.value.trim();
    if (!prompt) return;

    const bars = parseInt(barsSelect.value, 10) || 8;

    // UI Loading state
    btnGenerate.disabled = true;
    generationSpinner.classList.remove('hidden');
    studioCard.classList.add('hidden');
    spinnerStatus.textContent = `Composing ${bars}-bar beat with Gemini AI...`;

    try {
      const res = await fetch('/api/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ prompt, bars }),
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || 'Generation failed');
      }

      const beat = await res.json();
      state.currentBeat = beat;
      state.currentSlug = beat._slug;
      state.currentVersion = beat._version;
      state.availableVersions = [beat._version];

      showToast(`Beat "${beat.title}" created successfully!`, 'success');

      // Refresh library & display
      await loadLibrary();
      displayBeat(beat);
    } catch (err) {
      showToast(`Error: ${err.message}`, 'error');
    } finally {
      btnGenerate.disabled = false;
      generationSpinner.classList.add('hidden');
    }
  });

  // 6. Tweak Beat Form Handler
  tweakForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const instruction = tweakInput.value.trim();
    if (!instruction || !state.currentSlug) return;

    btnTweak.disabled = true;
    btnTweak.textContent = 'Tweaking...';

    try {
      const res = await fetch('/api/tweak', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          slug: state.currentSlug,
          version: state.currentVersion,
          instruction: instruction,
        }),
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || 'Tweak failed');
      }

      const updatedBeat = await res.json();
      tweakInput.value = '';
      showToast(`Tweak applied! Created v${updatedBeat._version}`, 'success');

      await loadLibrary();
      loadBeat(updatedBeat._slug, updatedBeat._version);
    } catch (err) {
      showToast(`Tweak Error: ${err.message}`, 'error');
    } finally {
      btnTweak.disabled = false;
      btnTweak.textContent = 'Apply Tweak';
    }
  });

  // 7. Preset Chips
  document.querySelectorAll('.preset-chip').forEach(chip => {
    chip.addEventListener('click', () => {
      promptInput.value = chip.dataset.prompt;
      promptInput.focus();
    });
  });

  document.querySelectorAll('.tweak-chip').forEach(chip => {
    chip.addEventListener('click', () => {
      tweakInput.value = chip.dataset.tweak;
      tweakInput.focus();
    });
  });

  // 8. Player Event Listeners & Transport
  btnPlay.addEventListener('click', () => {
    window.beatPlayer.togglePlay();
  });

  btnStop.addEventListener('click', () => {
    window.beatPlayer.stop();
    window.beatVisualizer.clearPlayhead();
  });

  btnLoop.addEventListener('click', () => {
    window.beatPlayer.isLooping = !window.beatPlayer.isLooping;
    btnLoop.classList.toggle('active', window.beatPlayer.isLooping);
  });

  masterVolume.addEventListener('input', (e) => {
    window.beatPlayer.setVolume(e.target.value / 100);
  });

  // Player callbacks
  window.beatPlayer.onStepChange = (stepIndex, bar, beat, subStep) => {
    window.beatVisualizer.updatePlayhead(stepIndex, bar, beat, subStep);
  };

  window.beatPlayer.onStateChange = (isPlaying) => {
    if (isPlaying) {
      iconPlay.classList.add('hidden');
      iconPause.classList.remove('hidden');
      playText.textContent = 'Pause';
    } else {
      iconPlay.classList.remove('hidden');
      iconPause.classList.add('hidden');
      playText.textContent = 'Play';
    }
  };

  // Keyboard Spacebar Shortcut
  window.addEventListener('keydown', (e) => {
    if (e.code === 'Space' && e.target.tagName !== 'INPUT' && e.target.tagName !== 'TEXTAREA') {
      e.preventDefault();
      window.beatPlayer.togglePlay();
    }
  });

  // 9. DAW & Export Actions
  btnOpenFL.addEventListener('click', async () => {
    if (!state.currentSlug) return;
    btnOpenFL.disabled = true;
    try {
      const res = await fetch(`/api/beats/${state.currentSlug}/${state.currentVersion}/open`, {
        method: 'POST',
      });
      const data = await res.json();
      if (data.fl_studio_launched) {
        showToast('🔥 Launched beat directly in FL Studio!', 'success');
      } else {
        showToast('📂 Revealed folder in Finder/Explorer for drag-and-drop', 'info');
      }
    } catch (err) {
      showToast(`Error: ${err.message}`, 'error');
    } finally {
      btnOpenFL.disabled = false;
    }
  });

  btnDownloadMidi.addEventListener('click', () => {
    if (!state.currentSlug) return;
    const downloadUrl = `/api/beats/${state.currentSlug}/${state.currentVersion}/midi`;
    const a = document.createElement('a');
    a.href = downloadUrl;
    a.download = `${state.currentSlug}_v${state.currentVersion}.mid`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    showToast(`Downloading MIDI v${state.currentVersion}...`, 'success');
  });

  btnViewJson.addEventListener('click', () => {
    if (!state.currentBeat) return;
    jsonCode.textContent = JSON.stringify(state.currentBeat, null, 2);
    jsonModal.showModal();
  });

  btnCloseModal.addEventListener('click', () => {
    jsonModal.close();
  });

  btnCopyJson.addEventListener('click', () => {
    if (navigator.clipboard && jsonCode.textContent) {
      navigator.clipboard.writeText(jsonCode.textContent);
      showToast('Copied JSON schema to clipboard!', 'success');
      jsonModal.close();
    }
  });

  btnRefreshLibrary.addEventListener('click', () => {
    loadLibrary();
    showToast('Library refreshed', 'info');
  });

  // Initial Load
  loadSystemConfig();
  loadLibrary().then(() => {
    // If beats exist, load the latest one automatically
    if (state.libraryBeats.length > 0) {
      const latest = state.libraryBeats[0];
      loadBeat(latest.slug, latest.latest_version);
    }
  });
});
