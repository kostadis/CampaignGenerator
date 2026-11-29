# cg Command Contract

| Invocation | Behavior |
| --- | --- |
| `cg`, `cg --help`, `cg -h` | Print the CampaignGenerator command index and exit successfully. |
| `cg NAME --help`, `cg NAME -h` | Delegate the original help token when NAME provides native help. If NAME is a known server without native help, print its purpose and usage and exit successfully before loading it. |
| `cg NAME ACTION --help` | Delegate ACTION and its help token without interpreting child syntax. |
| `cg NAME [ARGS...]` | Delegate to the standalone entry point with the original tokens, streams and working directory. |
| `cg UNKNOWN` | Identify the unknown name, suggest `cg --help`, and exit nonzero. No other command is loaded. |

Only supported installed names from the CampaignGenerator distribution are accepted. The index shows each once, with its exact spelling. Child errors and exit codes belong to the selected command. Loading a child may require the command's own optional dependency or configuration.

The web Setup reference invokes the fixed command `cg --help` via the existing runner and shows its result. The index cannot be used to send arbitrary commands to the server.
