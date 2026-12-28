ARG BASE
FROM ${BASE} AS runtime
COPY bundle.sh /bundle.sh
RUN set -e; P=/opt/harness/python; mkdir -p $P/bin $P/lib; \
    PY=$(readlink -f "$(command -v python3)"); \
    LIB=$(python3 -c 'import sysconfig; print(sysconfig.get_path("stdlib"))'); \
    cp "$PY" $P/bin/python3; cp -a "$LIB" $P/lib/; \
    cd $P/lib/$(basename "$LIB"); rm -rf site-packages dist-packages test idlelib tkinter ensurepip config-*; \
    find . -name __pycache__ -prune -exec rm -rf {} +; \
    sh /bundle.sh $P "$PY" lib-dynload/*.so; \
    python3 -m compileall -q --invalidation-mode unchecked-hash . || true

FROM ${BASE} AS app
ARG VERSION=v1
COPY python/agent.py python/harness.json /opt/harness/python/
RUN echo "$VERSION" > /opt/harness/python/VERSION

FROM scratch
COPY --link --from=runtime /opt/harness /opt/harness
COPY --link --from=app /opt/harness /opt/harness
