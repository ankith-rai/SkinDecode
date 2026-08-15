FROM node:22-alpine

WORKDIR /app

# No lockfile is committed yet, so this installs from package.json. Commit the
# generated package-lock.json and switch to `npm ci` once dependencies settle.
COPY package.json ./
RUN npm install

COPY . .

EXPOSE 3000

CMD ["npm", "run", "dev"]
