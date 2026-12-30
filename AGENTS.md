# Saturnadot Engine: rules for agents

## No commits

The agent never makes git commits, and never pushes. It leaves its changes in the working tree and says what it changed;
the user reviews and commits them.

## Only Saturnadot is modified

The agent changes files in this repository only. `saturn-fullset` (Janus), beside this folder, is another project: it can
be read, but never modified. The same goes for anything else outside this folder. If something is missing or fails there,
tell the user instead of changing it.
