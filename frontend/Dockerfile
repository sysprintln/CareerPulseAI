# Stage 1: Build the React application
FROM node:20-alpine AS builder

WORKDIR /app

COPY package*.json ./
RUN npm ci

ARG VITE_API_BASE
ENV VITE_API_BASE=${VITE_API_BASE}

COPY . .
RUN npm run build


# Stage 2: Serve static assets as non-root nginx user
FROM nginx:1.25-alpine

# Remove default static assets
RUN rm -rf /usr/share/nginx/html/*

# Copy built assets with ownership set to nginx user/group
COPY --from=builder --chown=nginx:nginx /app/dist /usr/share/nginx/html

# Optional: custom non-root nginx config listening on 8080
# COPY nginx.conf /etc/nginx/conf.d/default.conf

# Ensure nginx user owns runtime and cache directories
RUN chown -R nginx:nginx /var/cache/nginx /var/log/nginx /etc/nginx/conf.d \
    && touch /var/run/nginx.pid \
    && chown -R nginx:nginx /var/run/nginx.pid

USER nginx

EXPOSE 8080

CMD ["nginx", "-g", "daemon off;"]