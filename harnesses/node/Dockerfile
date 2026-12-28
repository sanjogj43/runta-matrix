# A harness pack is an OCI image that only contains /opt/harness/<name>.
# Two layers: a big runtime that rarely changes, and a small app that often does.
ARG BASE
FROM ${BASE} AS runtime
COPY bundle.sh /bundle.sh
COPY node/gen_modules.js /gen_modules.js
RUN P=/opt/harness/node; mkdir -p $P/bin \
 && cp "$(readlink -f "$(command -v node)")" $P/bin/node \
 && sh /bundle.sh $P $P/bin/node \
 && node /gen_modules.js $P/node_modules

FROM ${BASE} AS app
ARG VERSION=v1
COPY node/agent.js node/harness.json /opt/harness/node/
RUN echo "$VERSION" > /opt/harness/node/VERSION

FROM scratch
COPY --link --from=runtime /opt/harness /opt/harness
COPY --link --from=app /opt/harness /opt/harness
