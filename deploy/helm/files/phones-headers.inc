# What the API believes about a phone's request, always written here.
include @GATEWAY_DIR@/gateway-secret.inc;
proxy_http_version 1.1;
proxy_set_header X-Mpp-Zone $mpp_zone;
proxy_set_header X-Mpp-Client-Address $remote_addr;
proxy_set_header X-Mpp-Client-Verify $ssl_client_verify;
proxy_set_header X-Mpp-Client-Cert $ssl_client_escaped_cert;
proxy_set_header X-Mpp-Received-Forwarding "";
proxy_set_header Host $http_host;
proxy_set_header Cookie "";
proxy_set_header X-Real-IP $remote_addr;
proxy_set_header X-Forwarded-For $remote_addr;
proxy_set_header X-Forwarded-Proto https;
