# Every tool that reads files. Each run is a new container with no network (osv-scanner excepted).
FROM debian:12-slim AS get
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl
WORKDIR /get
RUN set -e; mkdir bin; \
 take() { curl -fsSL -o "$1" "https://github.com/$2"; echo "$3  $1" | sha256sum -c -; }; \
 take gitleaks.tgz gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz 551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb; \
 take trivy.tgz aquasecurity/trivy/releases/download/v0.77.0/trivy_0.77.0_Linux-64bit.tar.gz c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6; \
 take shellcheck.tgz koalaman/shellcheck/releases/download/v0.12.0/shellcheck-v0.12.0.linux.x86_64.tar.gz 11b3672390576d2dc9d7172d52d51a90f917100b07e0f840a1a96bcc6bc9294e; \
 take bin/hadolint hadolint/hadolint/releases/download/v2.16.1/hadolint-linux-x86_64 a61d39d96e6567f80066a978f37374116392ebae7024f1e09130eb1c96402244; \
 take bin/osv-scanner google/osv-scanner/releases/download/v2.7.1/osv-scanner_linux_amd64 fb7dab19a8bd9bbe5c3189f09d4b7ee1820c9553a23bac202648a56efd2f6ee8; \
 tar -xzf gitleaks.tgz -C bin gitleaks; tar -xzf trivy.tgz -C bin trivy; \
 tar -xzf shellcheck.tgz --strip-components=1 -C bin shellcheck-v0.12.0/shellcheck; chmod +x bin/*

FROM python:3.12-slim
RUN pip install --no-cache-dir bandit==1.9.4 semgrep==1.189.0 zizmor==1.33.1
COPY --from=get /get/bin/ /usr/local/bin/
ENV HOME=/tmp SEMGREP_SEND_METRICS=off SEMGREP_ENABLE_VERSION_CHECK=0 XDG_CACHE_HOME=/tmp
USER 65534:65534
