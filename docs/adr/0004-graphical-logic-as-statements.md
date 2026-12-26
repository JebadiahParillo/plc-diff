# Show ladder and function blocks as statements, or fall back to XML

LAD and FBD networks are stored as parts joined by wires, numbered with ids that change on every export. Each adapter turns its own XML into the same small graph (`plcmodel.adapters.graph`), which writes statements such as `#Motor := (#Start OR #Motor) AND NOT #Stop` and `#T1:TON(IN := #Motor, PT := T#5s)`. A reviewer reads the change without opening the vendor's tool, and ids, positions and part order can't cause a false change. A drawing the text can't show faithfully raises `Unsupported` and is printed as tidied XML instead: ugly, but never wrong or missing.

## Considered options

- **A sorted wire list** (the first plan): simpler and just as stable, but a reviewer would have to redraw the network in their head.
- **Drawing the network**: what a reviewer wants most, and Bet 2's scope 4. It can build on the same graph.
- **Rockwell rungs through the graph as well**: they already have a neutral text that Rockwell users know, so that is kept and only broken at its branches.
