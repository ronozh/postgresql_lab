# Stage 1: build the React app into static files (dist/).
FROM node:24-alpine AS build
WORKDIR /web
# Dependencies before the code, so editing src/ doesn't re-run npm ci.
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

# Stage 2: nginx serves the files and proxies the API. Node isn't in the
# final image: it is only needed to build.
FROM nginx:1-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
