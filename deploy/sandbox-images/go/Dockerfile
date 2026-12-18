FROM golang:1.22-bookworm@sha256:3d699e4d15d0f8f13c9195c0632a16702b8cbdece2955af1c23b37ae5d55a253

# Pre-warm Go stdlib + testing build cache in a read-only directory under /opt
# so runtime QC can symlink cache buckets into the 64MB /tmp tmpfs and run
# `go test` under SANDBOX_SECURITY_FLAGS (--network=none, --read-only).
RUN mkdir -p /opt/factory/gocache /tmp/warm \
    && printf 'module warm\n\ngo 1.22\n' > /tmp/warm/go.mod \
    && printf 'package warm\n\nimport (\n\t"bufio"\n\t"bytes"\n\t"encoding/json"\n\t"flag"\n\t"fmt"\n\t"io"\n\t"math"\n\t"os"\n\t"os/exec"\n\t"path/filepath"\n\t"regexp"\n\t"sort"\n\t"strconv"\n\t"strings"\n\t"testing"\n\t"time"\n)\n\nfunc TestWarm(t *testing.T) {\n\t_ = bufio.NewScanner\n\t_ = bytes.NewBuffer\n\t_ = json.Marshal\n\t_ = flag.NewFlagSet\n\t_ = fmt.Sprint\n\t_ = io.ReadAll\n\t_ = math.Round\n\t_ = os.ReadFile\n\t_ = exec.Command\n\t_ = filepath.Join\n\t_ = regexp.Compile\n\t_ = sort.Strings\n\t_ = strconv.Itoa\n\t_ = strings.TrimSpace\n\t_ = time.Now\n}\n' > /tmp/warm/warm_test.go \
    && cd /tmp/warm \
    && GOCACHE=/opt/factory/gocache go install std \
    && GOCACHE=/opt/factory/gocache go test -v ./... \
    && rm -rf /tmp/warm \
    && chmod -R a+rX /opt/factory/gocache

COPY run-tests /opt/factory/run-tests
RUN chmod 0555 /opt/factory/run-tests

LABEL org.opencontainers.image.title="thefactory sandbox-test-go" \
      org.opencontainers.image.description="Offline Go test runner with pre-warmed stdlib GOCACHE"
