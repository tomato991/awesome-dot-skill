PY ?= python3
PREFIX ?= $(HOME)/.local/share/agent-workflow-kit
BIN ?= $(HOME)/.local/bin

.PHONY: help doctor test regression demo check release-check install uninstall clean

help:
	@echo "make doctor        # environment check"
	@echo "make test          # offline unit tests"
	@echo "make regression    # negative-case regression (zero tests / fake green)"
	@echo "make demo          # bare-repo demo: claim, verify, dry-run publish"
	@echo "make check         # everything that runs without network"
	@echo "make release-check # check + secret/path scan of the tree"
	@echo "make install       # install.sh --prefix $(PREFIX)"
	@echo "make uninstall"

doctor:
	@$(PY) -c "import sys;print('python', sys.version.split()[0]);raise SystemExit(0 if sys.version_info>=(3,8) else 1)"
	@git --version
	@echo "ok"

test:
	@$(PY) -m unittest discover -s tests -t tests -v

regression:
	@$(PY) tests/test_publish_gate.py -v
	@echo "regression: zero-tests and fake-green must both be refused (see test_publish_gate)"

demo:
	@sh examples/local-bare-demo.sh

check: doctor test regression demo
	@echo "ALL CHECKS PASS"

release-check: check
	@sh examples/scan-tree.sh

install:
	@sh ./install.sh --prefix "$(PREFIX)" --bin "$(BIN)"

uninstall:
	@sh ./install.sh --prefix "$(PREFIX)" --bin "$(BIN)" --uninstall

clean:
	@find . -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
