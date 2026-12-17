{{- define "ib-status.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "ib-status.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- $name := default .Chart.Name .Values.nameOverride -}}
{{- if contains $name .Release.Name -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{- define "ib-status.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/part-of: ib-status
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{ include "ib-status.selectorLabels" . }}
{{- end -}}

{{- define "ib-status.selectorLabels" -}}
app.kubernetes.io/name: {{ include "ib-status.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{/* Component selector labels: include "ib-status.componentSelector" (dict "ctx" . "component" "api") */}}
{{- define "ib-status.componentSelector" -}}
{{ include "ib-status.selectorLabels" .ctx }}
app.kubernetes.io/component: {{ .component }}
{{- end -}}

{{- define "ib-status.componentLabels" -}}
{{ include "ib-status.labels" .ctx }}
app.kubernetes.io/component: {{ .component }}
{{- end -}}

{{- define "ib-status.serviceAccountName" -}}
{{- if .Values.serviceAccount.create -}}
{{- default (include "ib-status.fullname" .) .Values.serviceAccount.name -}}
{{- else -}}
{{- default "default" .Values.serviceAccount.name -}}
{{- end -}}
{{- end -}}

{{- define "ib-status.image" -}}
{{- $tag := default .ctx.Chart.AppVersion .ctx.Values.image.tag -}}
{{- printf "%s/ib-status-%s:%s" .ctx.Values.image.registry .component $tag -}}
{{- end -}}

{{- define "ib-status.dbHost" -}}
{{- default (printf "%s-postgresql" .Release.Name) .Values.database.host -}}
{{- end -}}

{{/* Environment shared by api, worker and migration job. */}}
{{- define "ib-status.dbEnv" -}}
- name: DB_HOST
  value: {{ include "ib-status.dbHost" . | quote }}
- name: DB_PORT
  value: {{ .Values.database.port | quote }}
- name: DB_NAME
  value: {{ .Values.database.name | quote }}
- name: DB_USER
  value: {{ .Values.database.user | quote }}
- name: DB_PASSWORD_FILE
  value: /var/run/secrets/ib-status/db/password
{{- end -}}

{{/* Secret mounted as a file (not an env var). */}}
{{- define "ib-status.dbSecretVolume" -}}
- name: db-secret
  secret:
    secretName: {{ .Values.database.existingSecret }}
    defaultMode: 0440
    items:
      - key: password
        path: password
{{- end -}}

{{- define "ib-status.dbSecretMount" -}}
- name: db-secret
  mountPath: /var/run/secrets/ib-status/db
  readOnly: true
{{- end -}}

{{- define "ib-status.podSecurityContext" -}}
{{ toYaml .Values.podSecurityContext }}
{{- end -}}

{{- define "ib-status.containerSecurityContext" -}}
{{ toYaml .Values.containerSecurityContext }}
{{- end -}}
