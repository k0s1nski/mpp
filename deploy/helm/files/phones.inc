# Shared by both phone listeners: mutual TLS 1.3, and the API's yes before anything is forwarded.
server_name _;
server_tokens off;
access_log /dev/stdout mpp_gateway;

ssl_protocols TLSv1.3;
ssl_certificate @GATEWAY_DIR@/gateway.crt;
ssl_certificate_key @GATEWAY_DIR@/gateway.key;
ssl_client_certificate @GATEWAY_DIR@/device-ca.crt;
# "optional_no_ca" lets a client without a good certificate reach the gate below, which refuses it and
# counts the attempt. $ssl_client_verify is SUCCESS only for a certificate signed by the phones' authority.
ssl_verify_client optional_no_ca;
ssl_verify_depth 1;
# No resumption: each connection proves the phone again.
ssl_session_tickets off;
ssl_session_cache off;

client_max_body_size 16k;
client_body_timeout 10s;
client_header_timeout 10s;
limit_req zone=mpp_phones burst=40 nodelay;
limit_conn mpp_connections 20;

add_header Cache-Control "no-store" always;

error_page 403 = @closed;
error_page 495 496 = @rejected;
recursive_error_pages on;

location /api/v1/ {
    auth_request /_gate;
    proxy_pass http://@BACKEND@;
    include @GATEWAY_DIR@/phones-headers.inc;
    proxy_set_header X-Mpp-Route app;
}

# Anything else is asked at the gate too, so a scan counts as an attempt.
location / {
    auth_request /_gate;
    root /nonexistent;
    try_files /none =404;
}

location = /_gate {
    internal;
    proxy_pass http://@BACKEND@/internal/gate;
    proxy_method GET;
    proxy_pass_request_body off;
    include @GATEWAY_DIR@/phones-headers.inc;
    proxy_set_header Content-Length "";
    proxy_set_header X-Mpp-Route app;
}

# A certificate nginx itself refuses (expired, altered): recorded, then closed.
location @rejected {
    rewrite ^ /internal/gate break;
    proxy_pass http://@BACKEND@;
    proxy_method GET;
    proxy_pass_request_body off;
    proxy_intercept_errors on;
    include @GATEWAY_DIR@/phones-headers.inc;
    proxy_set_header Content-Length "";
    proxy_set_header X-Mpp-Route rejected;
}

location @closed {
    return 444;
}
