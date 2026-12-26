# The internal web address: the pages, and the API in the "console" zone.
server_name _;
server_tokens off;
access_log /dev/stdout mpp_gateway;
client_max_body_size 10m;

location /api/ {
    proxy_pass http://@BACKEND@;
    proxy_http_version 1.1;
    proxy_read_timeout 120s;
    include @GATEWAY_DIR@/gateway-secret.inc;
    proxy_set_header X-Mpp-Zone console;
    proxy_set_header X-Mpp-Client-Address $remote_addr;
    proxy_set_header X-Mpp-Received-Forwarding $mpp_relayed;
    proxy_set_header X-Mpp-Client-Verify "";
    proxy_set_header X-Mpp-Client-Cert "";
    proxy_set_header X-Mpp-Route "";
    proxy_set_header Host $http_host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
}

location / {
    proxy_pass http://@FRONTEND@;
    proxy_http_version 1.1;
    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
}
