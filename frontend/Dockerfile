# Match the Node.js version recorded in the project's .nvmrc.
FROM node:24.21.0-slim

# Create and use this directory inside the container.
WORKDIR /app/frontend

# Install locked dependencies before copying source code so this layer
# can be reused when only application code changes.
COPY package.json package-lock.json ./
RUN npm ci

# Copy frontend files after excluding local dependencies and configuration.
# The build context must be the frontend directory.
COPY . .

# Next.js reads this address when building its backend forwarding rules.
# The backend service name will be provided by Docker Compose.
# This is a public service address, not a place for secrets.
ARG FASTAPI_BASE_URL=http://backend:8000
ENV FASTAPI_BASE_URL=${FASTAPI_BASE_URL}

# Build the production application with build dependencies still available.
RUN npm run build

# Start the production server on all interfaces inside the container.
ENV NODE_ENV=production
CMD ["npm", "run", "start", "--", "--hostname", "0.0.0.0", "--port", "3000"]
