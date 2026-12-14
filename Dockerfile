FROM public.ecr.aws/amazonlinux/amazonlinux:2023-minimal@sha256:61651abb4788ccd16a5b9425e6f0827798b9750ec9d038b2e8c23181972edcfa

ARG EMULATOR_RPM_URL=https://downloads.aws.com/aws-emulator/packages/aws-emulator/LTS/latest/aws-emulator-x86_64.rpm
ARG EMULATOR_RPM_SHA256=3cf84d5220171cb53a6668aef2548af9c718fe52489cb2c2f6456aa797c5cc4f

RUN curl -fsSL "$EMULATOR_RPM_URL" -o /tmp/aws-emulator.rpm \
    && echo "$EMULATOR_RPM_SHA256  /tmp/aws-emulator.rpm" | sha256sum -c - \
    && rpm -i /tmp/aws-emulator.rpm \
    && rm -f /tmp/aws-emulator.rpm \
    && mkdir -p /home/emulator/.aws/emulator \
    && chown -R 1000:1000 /home/emulator

USER 1000

ENV HOME=/home/emulator \
    EMULATOR_BIND_ADDRESS=0.0.0.0 \
    EMULATOR_TELEMETRY=off

EXPOSE 9297

ENTRYPOINT ["aws-emulator"]
