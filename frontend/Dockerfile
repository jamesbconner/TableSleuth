FROM node:26-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:alpine
LABEL org.opencontainers.image.source="https://github.com/jamesbconner/TableSleuth" \
    org.opencontainers.image.licenses="Apache-2.0" \
    org.opencontainers.image.description="TableSleuth, web application"
# The base image can be weeks behind on security updates.
RUN apk upgrade --no-cache
# The nginx image fills in ${API_URL}, ${TABLESLEUTH_API_KEY} and ${NGINX_LOCAL_RESOLVERS} when it starts.
ENV NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
# 127.0.0.1 rather than localhost, which Alpine tries over IPv6 first.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --start-interval=1s --retries=3 \
    CMD wget -q --spider http://127.0.0.1/ || exit 1
