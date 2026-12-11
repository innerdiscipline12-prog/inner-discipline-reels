# V4 Media Acceptance: Homophone Handling

This isolated fix changes only rendered-media transcript matching. It does not
change V33 generation, script selection, TTS synthesis, publishing, or state
commit behavior.

## Matching policy

- Preserve the raw recognizer transcript and literal coverage.
- Apply explicit pronunciation equivalence only to the documented English
  homophone set `two` / `to` / `too`.
- Require ordered token matching; non-homophone substitutions receive no credit.
- Keep supporting-line (70%), hook/CTA (78%), and overall (82%) thresholds
  unchanged.
- Record each homophone substitution in the media acceptance report.
- Use verified actual-script provenance for intended spelling and meaning.
- Continue to block missing transcripts, invalid durations, and audio/video
  synchronization failures.

A homophone match establishes pronunciation, not orthographic identity. The
report therefore exposes both literal and phonetic coverage rather than
silently rewriting the transcript.
