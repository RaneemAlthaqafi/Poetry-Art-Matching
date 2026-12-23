# Static build served by nginx, which also forwards /api to the backend container.
FROM node:22-alpine AS build
WORKDIR /web
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
RUN mkdir -p /var/log/site   # the visit log (a volume in docker-compose.yml)
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 80
