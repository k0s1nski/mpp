{{- define "trading-back.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "trading-back.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{- define "trading-back.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "trading-back.labels" -}}
helm.sh/chart: {{ include "trading-back.chart" . }}
{{ include "trading-back.selectorLabels" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{- define "trading-back.selectorLabels" -}}
app.kubernetes.io/name: {{ include "trading-back.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/* Component-scoped names: (dict "root" $ "component" "backend") */}}
{{- define "trading-back.componentName" -}}
{{- printf "%s-%s" (include "trading-back.fullname" .root) .component | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "trading-back.componentLabels" -}}
{{ include "trading-back.labels" .root }}
app.kubernetes.io/component: {{ .component }}
{{- end }}

{{- define "trading-back.componentSelectorLabels" -}}
{{ include "trading-back.selectorLabels" .root }}
app.kubernetes.io/component: {{ .component }}
{{- end }}

{{- define "trading-back.secretName" -}}
{{- default (printf "%s-secrets" (include "trading-back.fullname" .)) .Values.secrets.existingSecret }}
{{- end }}

{{- define "trading-back.mobileSecretName" -}}
{{- printf "%s-mobile" (include "trading-back.fullname" .) }}
{{- end }}

{{- define "trading-back.image" -}}
{{- printf "%s:%s" .image.repository (default .root.Chart.AppVersion (toString .image.tag)) }}
{{- end }}

{{- define "trading-back.databaseHost" -}}
{{- if .Values.postgresql.enabled }}
{{- include "trading-back.componentName" (dict "root" . "component" "postgresql") }}
{{- else }}
{{- required "externalDatabase.host is required when postgresql.enabled=false" .Values.externalDatabase.host }}
{{- end }}
{{- end }}

{{- define "trading-back.databasePort" -}}
{{- if .Values.postgresql.enabled }}5432{{ else }}{{ .Values.externalDatabase.port }}{{ end }}
{{- end }}

{{- define "trading-back.databaseName" -}}
{{- if .Values.postgresql.enabled }}{{ .Values.postgresql.database }}{{ else }}{{ .Values.externalDatabase.database }}{{ end }}
{{- end }}

{{- define "trading-back.databaseUser" -}}
{{- if .Values.postgresql.enabled }}{{ .Values.postgresql.username }}{{ else }}{{ .Values.externalDatabase.username }}{{ end }}
{{- end }}

{{- define "trading-back.ollamaBaseUrl" -}}
{{- if .Values.config.ollamaBaseUrl }}
{{- .Values.config.ollamaBaseUrl }}
{{- else if .Values.ollama.enabled }}
{{- printf "http://%s:11434" (include "trading-back.componentName" (dict "root" . "component" "ollama")) }}
{{- else }}
{{- "http://localhost:11434" }}
{{- end }}
{{- end }}

{{- define "trading-back.trustedOrigins" -}}
{{- $origins := list "http://localhost:8080" "http://127.0.0.1:8080" }}
{{- if .Values.ingress.enabled }}
{{- $scheme := ternary "https" "http" .Values.ingress.tls.enabled }}
{{- $origins = append $origins (printf "%s://%s" $scheme .Values.ingress.host) }}
{{- end }}
{{- if .Values.mobile.enabled }}
{{- $origins = append $origins (printf "%s://%s" (ternary "https" "http" .Values.mobile.tls.enabled) .Values.mobile.consoleHost) }}
{{- end }}
{{- range .Values.config.extraTrustedOrigins }}
{{- $origins = append $origins . }}
{{- end }}
{{- join "," (uniq $origins) }}
{{- end }}

{{/* The gateway's web certificate, written by cert-manager. */}}
{{- define "trading-back.consoleTlsSecret" -}}
{{- printf "%s-console-tls" (include "trading-back.componentName" (dict "root" . "component" "gateway")) }}
{{- end }}

{{- define "trading-back.ingressTlsSecret" -}}
{{- default (printf "%s-tls" (include "trading-back.fullname" .)) .Values.ingress.tls.secretName }}
{{- end }}

{{/* The Secret whose ca.crt is the internal authority that devices must trust; empty without HTTPS. */}}
{{- define "trading-back.authoritySecret" -}}
{{- if and .Values.mobile.enabled .Values.mobile.tls.enabled }}
{{- include "trading-back.consoleTlsSecret" . }}
{{- else if and .Values.ingress.enabled .Values.ingress.tls.enabled }}
{{- include "trading-back.ingressTlsSecret" . }}
{{- end }}
{{- end }}

{{/* Environment shared by the backend and the collector. */}}
{{- define "trading-back.appEnv" -}}
- name: TRADING_REPOSITORY_ROOT
  value: /app/backend
- name: DATABASE_HOST
  value: {{ include "trading-back.databaseHost" . | quote }}
- name: DATABASE_PORT
  value: {{ include "trading-back.databasePort" . | quote }}
- name: DATABASE_NAME
  value: {{ include "trading-back.databaseName" . | quote }}
- name: DATABASE_USER
  value: {{ include "trading-back.databaseUser" . | quote }}
- name: DATABASE_PASSWORD_FILE
  value: /run/secrets/postgres_password
- name: SETTINGS_ENCRYPTION_KEY_FILE
  value: /run/secrets/settings_encryption_key
- name: DATA_ENCRYPTION_KEY_FILE
  value: /run/secrets/data_encryption_key
- name: DATA_INDEX_KEY_FILE
  value: /run/secrets/data_index_key
- name: OPENAI_API_KEY_FILE
  value: /run/secrets/openai_api_key
- name: MISTRAL_API_KEY_FILE
  value: /run/secrets/mistral_api_key
- name: OPENAI_MODEL
  value: {{ .Values.config.openaiModel | quote }}
- name: MISTRAL_MODEL
  value: {{ .Values.config.mistralModel | quote }}
- name: LLM_PROVIDER
  value: {{ .Values.config.llmProvider | quote }}
- name: OLLAMA_BASE_URL
  value: {{ include "trading-back.ollamaBaseUrl" . | quote }}
- name: OLLAMA_MODEL
  value: {{ .Values.config.ollamaModel | quote }}
- name: SUMMARY_PRICE_HISTORY_DAYS
  value: {{ .Values.config.summaryPriceHistoryDays | quote }}
- name: SUMMARY_NEWS_ARTICLES_PER_SCOPE
  value: {{ .Values.config.summaryNewsArticlesPerScope | quote }}
- name: TRUSTED_SETTINGS_ORIGINS
  value: {{ include "trading-back.trustedOrigins" . | quote }}
- name: TRUSTED_PROXIES
  value: {{ .Values.config.trustedProxies | default "*" | quote }}
- name: LOG_DIR
  value: /tmp/trading-back-logs
# The root filesystem is read-only: keep library caches (yfinance) in /tmp.
- name: HOME
  value: /tmp
- name: XDG_CACHE_HOME
  value: /tmp/.cache
{{- with .Values.config.extraEnv }}
{{ toYaml . }}
{{- end }}
{{- end }}

{{- define "trading-back.secretVolume" -}}
- name: app-secrets
  secret:
    secretName: {{ include "trading-back.secretName" . }}
    defaultMode: 0440
    items:
      - key: postgres-password
        path: postgres_password
      - key: settings-encryption-key
        path: settings_encryption_key
      - key: data-encryption-key
        path: data_encryption_key
      - key: data-index-key
        path: data_index_key
      - key: openai-api-key
        path: openai_api_key
      - key: mistral-api-key
        path: mistral_api_key
{{- end }}

{{/* Init container that waits until PostgreSQL accepts connections. */}}
{{- define "trading-back.waitForDatabase" -}}
- name: wait-for-database
  image: "{{ .Values.postgresql.image.repository }}:{{ .Values.postgresql.image.tag }}"
  imagePullPolicy: {{ .Values.postgresql.image.pullPolicy }}
  command:
    - sh
    - -c
    - |
      until pg_isready -h "$DATABASE_HOST" -p "$DATABASE_PORT" -U "$DATABASE_USER" -d "$DATABASE_NAME"; do
        echo "waiting for PostgreSQL at $DATABASE_HOST:$DATABASE_PORT"; sleep 2
      done
  env:
    - name: DATABASE_HOST
      value: {{ include "trading-back.databaseHost" . | quote }}
    - name: DATABASE_PORT
      value: {{ include "trading-back.databasePort" . | quote }}
    - name: DATABASE_NAME
      value: {{ include "trading-back.databaseName" . | quote }}
    - name: DATABASE_USER
      value: {{ include "trading-back.databaseUser" . | quote }}
  securityContext:
    {{- toYaml .Values.containerSecurityContext | nindent 4 }}
  resources:
    requests:
      cpu: 10m
      memory: 16Mi
    limits:
      memory: 64Mi
{{- end }}
