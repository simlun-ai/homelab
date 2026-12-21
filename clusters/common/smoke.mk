.PHONY: smoke-test smoke-test-infrastructure smoke-test-workload
smoke-test: private override SMOKE_SUITE := all
smoke-test-infrastructure: private override SMOKE_SUITE := infrastructure
smoke-test-workload: private override SMOKE_SUITE := workload

# Run both suites in one process so they share clients and a single result.
smoke-test smoke-test-infrastructure smoke-test-workload: check-talosctl check-kubectl
	@"$(HOMELAB_PYTHON)" -I -B "$(SCOPE)/smoke-tests/$(SMOKE_RUNNER)" \
	  --ram-root "$(RAM_ROOT)" --suite "$(SMOKE_SUITE)"
