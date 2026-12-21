#!/usr/bin/env bash
# Validate both projects before asking Bazel to build anything.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$PWD/target/tools/bin:$PATH"
for project in . examples/consumer; do
    (cd "$project" && rpack check && rpack install --locked && rpack tree)
done

# Reuse trusted compiler outputs between the two independent Bazel roots.
cache="$PWD/target/bazel-cache"
run_bazel() {
    local action=$1
    shift
    bazel --batch --host_jvm_args=-Xmx1536m "$action" --jobs="${RATTLEX_JOBS:-2}" \
        --disk_cache="$cache" --lockfile_mode=error "$@"
}
run_bazel build //:rattlex_http
run_bazel test --test_output=errors //:rattlex_http_test
cd examples/consumer
run_bazel run //:consumer
python3 ../../tests/http.py bazel-bin/consumer
