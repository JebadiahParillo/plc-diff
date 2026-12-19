# Diff the canonical model, never the export files, and never drop content

Exports are full of noise (reordering, GUIDs, UIds, timestamps), so the differ only compares the vendor-neutral program model, where every item has a stable key and children are sorted. Each adapter strips the noise of its own format. Anything an adapter cannot model yet is kept as canonical `Unmodelled` text and diffed as text, listed first in the comment, because a change a reviewer never sees is worse than an ugly one.

## Considered options

- **Text diff of normalised XML** (sort, strip noise, then line diff): quicker to build, and what the existing hobby tools do. Rejected: still noisy across formats, says nothing a reviewer can act on ("line 4012 changed"), and gives the compliance kit nothing to import.
