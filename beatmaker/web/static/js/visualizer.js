/**
 * Beatmaker UI Visualizer
 * 
 * Renders the 16-step drum matrix and melodic piano-roll lanes,
 * and animates the playhead in sync with Web Audio playback.
 */

const NOTE_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];

function midiPitchToName(pitch) {
  const octave = Math.floor(pitch / 12) - 1;
  const name = NOTE_NAMES[pitch % 12];
  return `${name}${octave}`;
}

class BeatVisualizer {
  constructor() {
    this.matrixContainer = document.getElementById('drum-matrix');
    this.tracksContainer = document.getElementById('melodic-tracks');
    this.counterEl = document.getElementById('transport-counter');
    this.currentBeat = null;
    this.activeBar = 0;
  }

  render(beatData) {
    this.currentBeat = beatData;
    this.renderDrumMatrix(beatData);
    this.renderMelodicTracks(beatData);
  }

  renderDrumMatrix(beat) {
    if (!this.matrixContainer) return;
    this.matrixContainer.innerHTML = '';

    const drums = beat.drums;
    if (!drums || !drums.patterns) return;

    // Use pattern from bar 0 (or first available pattern)
    const patternKey = (drums.arrangement && drums.arrangement[0]) || Object.keys(drums.patterns)[0];
    const pattern = drums.patterns[patternKey];
    if (!pattern) return;

    // Standard ordering for drum display
    const orderedKeys = Object.keys(pattern).sort((a, b) => {
      const order = ['kick', 'snare', 'clap', 'closed_hat', 'open_hat', 'tom', 'perc'];
      const indexA = order.findIndex(o => a.toLowerCase().includes(o));
      const indexB = order.findIndex(o => b.toLowerCase().includes(o));
      return (indexA === -1 ? 99 : indexA) - (indexB === -1 ? 99 : indexB);
    });

    for (const drumName of orderedKeys) {
      const grid = pattern[drumName] || '................';
      const row = document.createElement('div');
      row.className = 'drum-row';

      const label = document.createElement('div');
      label.className = 'drum-label';
      label.textContent = drumName.replace(/_/g, ' ');

      const track = document.createElement('div');
      track.className = 'drum-steps-track';
      track.dataset.drum = drumName;

      for (let i = 0; i < 16; i++) {
        const char = i < grid.length ? grid[i] : '.';
        const cell = document.createElement('div');
        cell.className = 'step-cell';
        cell.dataset.step = i;

        if (char === 'X') {
          cell.classList.add('hit-accent');
          cell.title = 'Accent';
        } else if (char === 'x') {
          cell.classList.add('hit-normal');
          cell.title = 'Hit';
        } else if (char === 'g') {
          cell.classList.add('hit-ghost');
          cell.title = 'Ghost';
        }

        track.appendChild(cell);
      }

      row.appendChild(label);
      row.appendChild(track);
      this.matrixContainer.appendChild(row);
    }
  }

  renderMelodicTracks(beat) {
    if (!this.tracksContainer) return;
    this.tracksContainer.innerHTML = '';

    if (!beat.tracks || beat.tracks.length === 0) {
      this.tracksContainer.innerHTML = '<div class="empty-state">No melodic tracks present in this beat.</div>';
      return;
    }

    const totalBeats = (beat.bars || 8) * 4;

    for (const track of beat.tracks) {
      const lane = document.createElement('div');
      lane.className = 'melodic-track-lane';

      const header = document.createElement('div');
      header.className = 'lane-header';

      const title = document.createElement('span');
      title.className = 'lane-title';
      title.textContent = track.name;

      const count = document.createElement('span');
      count.className = 'lane-notes-count';
      count.textContent = `${track.notes ? track.notes.length : 0} notes`;

      header.appendChild(title);
      header.appendChild(count);
      lane.appendChild(header);

      const roll = document.createElement('div');
      roll.className = 'lane-piano-roll';

      if (track.notes) {
        const isBass = track.name.toLowerCase().includes('bass') || track.name.includes('808');
        for (const note of track.notes) {
          const leftPercent = (note.start_beat / totalBeats) * 100;
          const widthPercent = Math.max(1.2, (note.dur_beat / totalBeats) * 100);

          const block = document.createElement('div');
          block.className = 'note-block';
          if (isBass) block.classList.add('bass-note');
          block.style.left = `${leftPercent}%`;
          block.style.width = `${widthPercent}%`;
          block.textContent = midiPitchToName(note.pitch);
          block.title = `${midiPitchToName(note.pitch)} | Start: Beat ${note.start_beat.toFixed(1)} | Dur: ${note.dur_beat.toFixed(1)}`;

          roll.appendChild(block);
        }
      }

      lane.appendChild(roll);
      this.tracksContainer.appendChild(lane);
    }
  }

  updatePlayhead(stepIndex, bar, beat, subStep) {
    // 1. Update time counter display
    if (this.counterEl) {
      const pad = (n) => String(n).padStart(2, '0');
      this.counterEl.textContent = `${pad(bar)} : ${pad(beat)} : ${pad(subStep)}`;
    }

    // 2. Highlight step in drum matrix
    const stepInBar = (stepIndex % 16);
    const cells = document.querySelectorAll('.step-cell');
    cells.forEach(cell => {
      if (parseInt(cell.dataset.step, 10) === stepInBar) {
        cell.classList.add('current-playhead');
      } else {
        cell.classList.remove('current-playhead');
      }
    });
  }

  clearPlayhead() {
    const cells = document.querySelectorAll('.step-cell.current-playhead');
    cells.forEach(c => c.classList.remove('current-playhead'));
    if (this.counterEl) {
      this.counterEl.textContent = '01 : 01 : 01';
    }
  }
}

window.beatVisualizer = new BeatVisualizer();
