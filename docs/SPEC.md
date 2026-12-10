# Sparse request format

An input segment identifies its logical `length` and feature `width`. Physical groups have `rows` and a string mask `valid`. An active record carries an absolute `position`, feature `values`, and gate logits keyed by expert. Padding does not reserve a position or contribute to routing.

The route uses up to `top_k` experts per active token and normalizes selected logits under a positive temperature. The expert library can run a model inventory or verify provided expert responses. Each response associates a value with one expert and absolute position. The assembler tracks ready, waiting, and padding states for each logical position. It records additional received addresses separately.
