SHELL := /bin/sh
.DEFAULT_GOAL := help

PACKAGE ?= agent-memory-tools
CMD ?= agent-memory
PIPX ?= pipx
DB ?= $(or $(AGENT_MEMORY_DB),$(HOME)/.local/share/agent-memory-tools/memory.db)
MCP ?= 0
INSTALL_SPEC := $(if $(filter 1,$(MCP)),.[mcp],.)
export PACKAGE CMD PIPX DB MCP INSTALL_SPEC MEMORY_DIR

.PHONY: help shell test lint build check-pipx check-command install install-editable uninstall reinstall update verify backup

## Show available commands
help:
	@printf '%s\n' 'Available targets:'
	@awk '\
		/^## / { help = substr($$0, 4); next } \
		/^[a-zA-Z0-9_.-]+:/ { \
			if (help != "") { \
				target = $$1; \
				sub(/:.*/, "", target); \
				printf "  %-24s %s\n", target, help; \
				help = ""; \
			} \
		} \
	' $(MAKEFILE_LIST) | sort

## Open an interactive development container
shell:
	./scripts/devshell

## Run the full test suite in Podman
test:
	./scripts/in-container ./scripts/test

## Check Python and shell code in Podman
lint:
	./scripts/in-container ./scripts/lint

## Build the source archive and wheel in dist/ using Podman
build:
	./scripts/in-container --dist ./scripts/build

## Install with pipx (MCP=1 for the stdio server)
install: check-pipx
	"$$PIPX" install "$$INSTALL_SPEC"

## Install the CLI in editable mode for development
install-editable: check-pipx
	"$$PIPX" install --force --editable "$$INSTALL_SPEC"

## Uninstall the pipx app environment, keeping memory data untouched
uninstall: check-pipx
	"$$PIPX" uninstall "$$PACKAGE"

## Reinstall the CLI from the current checkout
reinstall: check-pipx
	"$$PIPX" install --force "$$INSTALL_SPEC"

## Update the installed CLI in order (repeat MCP=1 to keep the extra)
update: check-pipx
	$(MAKE) backup
	$(MAKE) test
	$(MAKE) reinstall
	$(MAKE) verify

## Verify the database (DB=/path/to/memory.db)
verify: check-command
	"$$CMD" --db "$$DB" verify

## Create a verified SQLite snapshot (DB=/path/to/memory.db)
backup: check-command
	"$$CMD" --db "$$DB" backup

check-pipx:
	@case "$$MCP" in 0|1) ;; *) echo "Use MCP=0 or MCP=1" >&2; exit 1 ;; esac
	@command -v "$$PIPX" >/dev/null 2>&1 || { echo "Install pipx first" >&2; exit 1; }

check-command:
	@test -n "$$DB" || { echo "DB is required" >&2; exit 1; }
	@test -z "$$MEMORY_DIR$$AGENT_MEMORY_DIR" || { echo "Unset MEMORY_DIR and AGENT_MEMORY_DIR; select a database file with DB" >&2; exit 1; }
	@command -v "$$CMD" >/dev/null 2>&1 || { echo "Run make install first" >&2; exit 1; }
