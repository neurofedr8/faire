# syntax=docker/dockerfile:1

ARG ALPINE_VERSION=3.24.2

# git-xet (Hugging Face's git-lfs transfer agent) has no musl binary: built from its release tag.
# git-annex talks to git-lfs servers itself and does not use it; `git lfs` run in a job does.
FROM alpine:${ALPINE_VERSION} AS git-xet
ARG GIT_XET_VERSION=0.2.1
RUN apk add --no-cache build-base cargo cmake git openssl-dev perl pkgconf \
 && cargo install --locked --root /opt/git-xet --git https://github.com/huggingface/xet-core \
    --tag git-xet-v${GIT_XET_VERSION} git_xet


FROM alpine:${ALPINE_VERSION}

# squashfuse: the xattr segfault fix (vasi/squashfuse#149) first shipped in 0.6.3. Alpine's stable
# repositories still carry 0.6.1, so this one package comes from `edge` (tagged repository, so
# nothing else is taken from it). Drop this block once the stable release has >= 0.6.3.
RUN echo "@edge https://dl-cdn.alpinelinux.org/alpine/edge/community" >> /etc/apk/repositories \
    && apk add --no-cache "squashfuse@edge>=0.6.3" \
    && apk info -v squashfuse

# Apptainer binds /etc/localtime into every container (and ReproNim's singularity_cmd binds a UTC
# zone over it): it must exist, which installing tzdata alone does not do on Alpine.
RUN apk add --no-cache \
    apptainer ca-certificates libseccomp squashfs-tools fuse2fs fuse-overlayfs gocryptfs \
    python3 py3-pip git git-annex git-lfs libgcc openssh-client curl bzip2 bash jq 7zip tzdata uv \
 && ln -sf /usr/share/zoneinfo/UTC /etc/localtime

COPY --from=git-xet /opt/git-xet/bin/git-xet /usr/local/bin/git-xet
RUN git lfs install --system --skip-repo \
 && git xet install --system

# faire lives in its own virtualenv; the patched squashfuse comes first on PATH
ENV PATH=/opt/faire/bin:/opt/squashfuse/bin:$PATH
COPY . /src/faire
RUN uv venv /opt/faire --python /usr/bin/python3 \
 && uv pip install --python /opt/faire/bin/python /src/faire \
 && rm -rf /src/faire \
 && faire --help >/dev/null \
 && apptainer --version \
 && git-annex version >/dev/null

# faire's merge drivers, for merges run by hand in the container too
RUN git config --system merge.faire-tsv.driver "faire merge-driver tsv %O %A %B %P" \
 && git config --system merge.faire-json.driver "faire merge-driver json %O %A %B %P"

ENTRYPOINT ["faire"]
CMD ["--help"]
