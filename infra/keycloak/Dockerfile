# Optimised Keycloak image for Render (dev environment on a 512 MB Starter instance).
# `kc.sh build` bakes build-time options in, so startup is faster and uses less memory.
FROM quay.io/keycloak/keycloak:26.4.7 AS builder
ENV KC_DB=postgres KC_HEALTH_ENABLED=true KC_METRICS_ENABLED=false \
    KC_FEATURES=organization KC_CACHE=local
RUN /opt/keycloak/bin/kc.sh build

FROM quay.io/keycloak/keycloak:26.4.7
COPY --from=builder /opt/keycloak/ /opt/keycloak/
COPY realm-gym-dev.json /opt/keycloak/data/import/realm-gym-dev.json
COPY themes/ /opt/keycloak/themes/
# Cap the heap so the JVM fits in 512 MB alongside metaspace and threads.
ENV JAVA_OPTS_KC_HEAP="-XX:MaxRAMPercentage=65 -XX:InitialRAMPercentage=30" \
    KC_PROXY_HEADERS=xforwarded KC_HTTP_ENABLED=true
# --import-realm skips realms that already exist, so restarts keep changes made in the console.
ENTRYPOINT ["/opt/keycloak/bin/kc.sh", "start", "--optimized", "--import-realm"]
