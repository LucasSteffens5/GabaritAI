FROM node:22.22.2-bookworm-slim
WORKDIR /workspace
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
EXPOSE 5173
