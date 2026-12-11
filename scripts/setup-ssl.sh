#!/bin/bash
# ============================================================================
# setup-ssl.sh — Obtient un certificat Let's Encrypt pour $DOMAIN et configure Nginx.
# Variables : DOMAIN (obligatoire), EMAIL, APP_DIR, NGINX_CONF.
# ============================================================================

set -e

APP_DIR="${APP_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"
DOMAIN="${DOMAIN:?Définir DOMAIN, ex: example.com}"
EMAIL="${EMAIL:-admin@example.com}"
WEBROOT="/var/www/certbot"
NGINX_CONF="${NGINX_CONF:-$APP_DIR/nginx.conf}"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo -e "${YELLOW}=== Configuration SSL pour ${DOMAIN} ===${NC}"

# 1. Verifier que le DNS resout
echo -e "\n${YELLOW}[1/5] Verification DNS...${NC}"
IP=$(dig +short ${DOMAIN} @8.8.8.8 A 2>/dev/null | head -1)
PUBLIC_IP=$(curl -s ifconfig.me)

if [ -z "$IP" ]; then
    echo -e "${RED}ERROR: DNS ne resout pas encore pour ${DOMAIN}${NC}"
    echo -e "Verifiez votre enregistrement A chez votre registrar."
    echo -e "IP attendue: ${PUBLIC_IP}"
    exit 1
fi

if [ "$IP" != "$PUBLIC_IP" ]; then
    echo -e "${RED}ERROR: ${DOMAIN} resout vers ${IP}, mais l'IP publique est ${PUBLIC_IP}${NC}"
    exit 1
fi

echo -e "${GREEN}OK: ${DOMAIN} -> ${IP}${NC}"

# 2. Arreter temporairement nginx (liberer port 80)
echo -e "\n${YELLOW}[2/5] Arret temporaire de Nginx...${NC}"
cd "$APP_DIR"
sg docker -c "docker compose stop nginx"

# 3. Obtenir le certificat Let's Encrypt
echo -e "\n${YELLOW}[3/5] Obtention du certificat SSL...${NC}"
sudo certbot certonly \
    --standalone \
    --non-interactive \
    --agree-tos \
    --email "$EMAIL" \
    -d "$DOMAIN" \
    --preferred-challenges http-01

# 4. Restaurer la config Nginx HTTPS
echo -e "\n${YELLOW}[4/5] Configuration Nginx HTTPS...${NC}"
cat > "$NGINX_CONF" << 'NGINX_EOF'
# ============================================================================
# nginx.conf — Reverse proxy HTTPS pour __DOMAIN__
# ============================================================================

# HTTP → HTTPS redirect + ACME challenge
server {
    listen 80;
    server_name __DOMAIN__;

    location /.well-known/acme-challenge/ {
        root /var/www/certbot;
    }

    location / {
        return 301 https://$host$request_uri;
    }
}

# HTTPS server
server {
    listen 443 ssl http2;
    server_name __DOMAIN__;

    ssl_certificate /etc/letsencrypt/live/__DOMAIN__/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/__DOMAIN__/privkey.pem;

    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers HIGH:!aNULL:!MD5;
    ssl_prefer_server_ciphers on;
    ssl_session_cache shared:SSL:10m;
    ssl_session_timeout 10m;

    add_header X-Frame-Options "SAMEORIGIN" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-XSS-Protection "1; mode=block" always;
    add_header Referrer-Policy "strict-origin-when-cross-origin" always;
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;

    gzip on;
    gzip_types text/plain text/css application/json application/javascript text/xml;
    gzip_min_length 256;

    location / {
        proxy_pass http://websearch-agent:4500;
        proxy_http_version 1.1;

        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";

        proxy_connect_timeout 60s;
        proxy_send_timeout 60s;
        proxy_read_timeout 60s;

        proxy_buffering on;
        proxy_buffer_size 4k;
        proxy_buffers 8 4k;
    }

    location /admin {
        allow 127.0.0.1;
        allow 172.16.0.0/12;
        allow 192.168.0.0/16;
        deny all;

        proxy_pass http://websearch-agent:4500/admin;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /health {
        proxy_pass http://websearch-agent:4500/health;
        access_log off;
    }

    location ~ /\. {
        deny all;
        access_log off;
        log_not_found off;
    }
}
NGINX_EOF
sed -i "s/__DOMAIN__/$DOMAIN/g" "$NGINX_CONF"

# 5. Redemarrer Nginx avec HTTPS
echo -e "\n${YELLOW}[5/5] Redemarrage de Nginx avec HTTPS...${NC}"
sed -i 's|"80:80"|"80:80"\n      - "443:443"|' docker-compose.yml
sg docker -c "docker compose up -d nginx"

# 6. Configurer le renouvellement automatique
echo -e "\n${YELLOW}[Bonus] Configuration du renouvellement auto...${NC}"
sudo systemctl enable certbot.timer
sudo systemctl start certbot.timer

echo -e "\n${GREEN}============================================${NC}"
echo -e "${GREEN}  SSL Configure avec succes!${NC}"
echo -e "${GREEN}  https://${DOMAIN}${NC}"
echo -e "${GREEN}============================================${NC}"
