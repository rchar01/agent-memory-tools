# Agent Memory Tools Branding

The folder, terminal and violet badge represent project knowledge available
from the command line. Edit the [SVG source](agent-memory-tools-forge-icon.svg).
Keep the [color and size reference](agent-memory-tools-forge-icon-tokens.css)
in sync with the SVG. All lettering is drawn with paths.

| 512 × 512 PNG | Use |
| --- | --- |
| [Transparent](agent-memory-tools-forge-avatar-transparent-512.png) | README and other light or dark surfaces |
| [Light](agent-memory-tools-forge-avatar-light-512.png) | Repository avatar on an opaque background |

## Export the Avatars

From the repository root, use the [development container](../../README.md#development)
to render both PNGs into a temporary directory:

```sh
out="$(mktemp -d)"
icon=assets/brand/agent-memory-tools-forge-icon.svg
./scripts/in-container rsvg-convert "$icon" > "${out:?}/agent-memory-tools-forge-avatar-transparent-512.png"
./scripts/in-container rsvg-convert -b '#f5f5f5' "$icon" > "$out/agent-memory-tools-forge-avatar-light-512.png"
```

Check the terminal outline and badge at 32 and 64 px on both themes.
Keep the full canvas so circular crops clear the terminal corners.

## License

Retain the copyright and permission notice in the [MIT License](../../LICENSE).
