FROM scratch
ARG SOURCE_REVISION
LABEL org.opencontainers.image.revision=${SOURCE_REVISION}
COPY server /server
USER 65534:65534
ENTRYPOINT ["/server"]
