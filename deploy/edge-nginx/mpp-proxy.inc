# Shared proxy settings for mpp.conf. The API trusts these headers from its proxies
# (TRUSTED_PROXIES): set them here, never pass the client's own values through.
proxy_http_version 1.1;
proxy_set_header Connection "";
proxy_set_header Host $host;
proxy_set_header X-Real-IP $remote_addr;
proxy_set_header X-Forwarded-For $remote_addr;
proxy_set_header X-Forwarded-Proto https;
proxy_set_header X-Forwarded-Host $host;
proxy_read_timeout 120s;
