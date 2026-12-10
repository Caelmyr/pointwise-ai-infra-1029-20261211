# Request path

Input normalization builds canonical tokens from active microbatch slots. Gates compute selected expert assignments. The expert module runs local affine models and parses external responses. The scatter pass composes each logical output position and identifies unsolicited outputs. The delivery store logs SQLite revisions indexed by client and job. The console dispatches local and HTTP requests and offers per-expert and transport diagnostics.
