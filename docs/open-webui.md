# Open WebUI: https://chat.akibaha.shop/

`apps/open-webui.json`을 기존 `homelab-apps` ApplicationSet이 읽고
`workloads/open-webui`를 `open-webui` namespace에 배포한다.
Ollama와 같은 클러스터에서 실행하므로 두 서비스 사이에는 VPN이 필요 없다.
클라우드 Dify에서 Ollama로 접근하는 WireGuard 연결은 별개다.

## 구성

- 이미지: `ghcr.io/open-webui/open-webui:v0.14.3`, Ollama가 포함되지 않은 기본 이미지.
- Ollama: `http://ollama.ollama.svc.cluster.local:11434`.
- Deployment 1 replica, `Recreate`, uvicorn worker 1개, 내장 SQLite 사용.
- CPU request 250m / limit 2, 메모리 request 512Mi / limit 2Gi.
- `/app/backend/data`를 `longhorn` 10Gi RWO PVC에 저장한다.
- Namespace/PVC는 Argo CD prune 및 Application 삭제 시 보존한다.
  직접 Namespace/PVC를 삭제하는 경우까지 보호하지는 않는다.
- 별도 GPU나 `workload=ai` 노드 배치는 필요하지 않다. 일반 워커에 배치하며
  기존 Ollama의 노드 배치와 리소스 설정을 변경하지 않는다.
- 첫 접속의 초기 설정 화면에서 직접 관리자 계정을 만든다.
  `ENABLE_SIGNUP=false`로 일반 회원가입은 비활성화한다.
- 세션 키는 `/app/backend/data/.webui_secret_key`에 자동 생성하고 PVC에 보존한다.
  Kubernetes Secret, ExternalSecret, AWS SSM, boto3는 필요하지 않다.
- 설정은 `ENABLE_PERSISTENT_CONFIG=false`로 Git의 환경변수를 기준으로 한다.
  관리 UI의 설정 변경은 다음 재시작 때 유지되지 않을 수 있으므로,
  유지할 일반 설정은 ConfigMap으로 반영한다.

대화, 계정, 업로드 데이터는 PVC에 남는다. Pod 교체 때 잠시 중단되며,
replica만 늘리는 방식의 확장은 하지 않는다. RAG/문서 처리를 사용하면
추가 메모리와 저장공간이 필요할 수 있다. 최초 기동에 임베딩 모델 등을
다운로드할 수 있어 외부 HTTPS/DNS 연결과 충분한 시작 시간이 필요하다.

## 첫 관리자 계정과 세션 키

Pod가 준비된 뒤 `https://chat.akibaha.shop`에 접속해 이름, 이메일,
비밀번호를 입력하고 관리자 계정을 만든다. 고정한 v0.14.3에서는 사용자가
없는 동안 초기 관리자 생성이 `ENABLE_SIGNUP`과 별도로 허용된다.
계정이 생긴 뒤에는 `ENABLE_SIGNUP=false`에 따라 일반 회원가입이 차단된다.
로그인 인증은 계속 활성화되어 있다. 이미 계정이 있는 PVC에서는
초기 생성 화면 대신 기존 계정으로 로그인한다.

첫 계정을 만든 사람이 관리자가 되므로 배포 후 본인이 먼저 초기 설정을
완료한다. 필요하면 초기 설정 동안 Cloudflare Access로 본인만 접근하도록 제한한다.

Docker 이미지의 기본 시작 스크립트가 `WEBUI_SECRET_KEY_FILE` 경로의 파일을
읽고, 없을 때만 키를 생성한다. 이 경로는 DB·대화·업로드와 같은 PVC 안에
있으므로 Pod를 교체해도 같은 키를 사용한다. 키 파일 내용은 출력하거나 Git에
저장하지 않고, 숨김 파일을 포함해 데이터 디렉터리 전체를 백업한다.
키 파일을 삭제하거나 PVC를 새로 만들면 다른 키가 생성되어 기존 세션과
암호화된 저장 데이터에 영향을 줄 수 있다.

기존에 외부에서 주입한 키로 정상 운영했던 데이터가 있다면 전환 전에 같은
키를 이 파일로 안전하게 이전한다. 기존의 `secret "open-webui" not found`로
아직 기동하지 못한 신규 설치에는 키 이전이 필요하지 않다.

변경을 Argo CD로 동기화하면 Deployment의 Secret 참조가 사라지고 Pod가
교체된다. 이전 ExternalSecret은 자동 prune 대상이며, AWS SSM 값 등록은
더 이상 필요하지 않다. SSM에 이미 만든 값이 있다면 이 변경이 삭제하지는 않는다.

## Gateway와 Cloudflare Tunnel

Open WebUI는 하위 경로를 지원하지 않아 `akibaha.shop/open-webui` 대신
`chat.akibaha.shop`의 `/`에서 서비스한다. Gateway에 새 `open-webui`
listener를 추가했고 앱의 HTTPRoute는 이 listener만 참조한다.
경로를 제거하거나 바꾸지 않으며 WebSocket 경로도 그대로 전달한다.
Ollama의 공개 HTTPRoute는 추가하지 않는다.

Cloudflare의 기존 Tunnel에 아래 공개 호스트를 **별도로 등록**한다.
이 저장소는 원격 관리 Tunnel의 hostname/DNS 설정을 변경하지 않는다.

1. 호스트 이름: `chat.akibaha.shop`, 경로 제한 없음.
2. Service URL: 기존 `akibaha.shop`과 같은 Envoy Service의 HTTP 80 주소.
3. HTTP Host Header를 덮어쓰는 옵션은 비워 원래 호스트를 전달하거나
   `chat.akibaha.shop`으로 지정한다. `akibaha.shop`으로 고정하면 새 Route가 매칭되지 않는다.
4. DNS가 해당 Tunnel로 연결됐는지 확인하고 HTTPS로 접속한다.

```bash
kubectl -n envoy-gateway-system get svc \
  -l gateway.envoyproxy.io/owning-gateway-namespace=gateway-system,gateway.envoyproxy.io/owning-gateway-name=tunnel-gateway
```

예를 들어 Service가 `envoy-example`이면 origin은
`http://envoy-example.envoy-gateway-system.svc.cluster.local:80`이다.
브라우저와 Cloudflare 사이에서 TLS를 종료하고 클러스터 내부에서는 HTTP를 사용한다.
HTTPRoute가 `X-Forwarded-Proto: https`를 설정하며 세션 쿠키는 Secure다.
Gateway request/backendRequest timeout은 600초로 설정했다. Cloudflare 등
앞단 프록시의 제한까지 연장하는 것은 아니므로 실제 응답 스트리밍을 확인한다.

주소를 바꾸려면 `gateway-resources/gateway.yaml`의 listener hostname,
`workloads/open-webui/httproute.yaml`의 hostname,
`kustomization.yaml`의 `WEBUI_URL`, Cloudflare 설정을 함께 바꾼다.

## 검증 및 배포

```bash
kubectl kustomize workloads/open-webui
kubectl get storageclass longhorn
```

Cloudflare 설정을 준비한 뒤 변경을 commit/push하면 기존
ApplicationSet이 자동 배포한다. Gateway listener는 `gateway-routes`
Application에서, 앱과 HTTPRoute는 `open-webui` Application에서 관리한다.
두 Application의 동기화가 완료됐는지 확인한다.

```bash
kubectl -n argocd get applications open-webui gateway-routes
kubectl -n open-webui get pvc,pods,svc
kubectl -n open-webui rollout status deployment/open-webui --timeout=900s
kubectl -n open-webui describe httproute open-webui
kubectl -n gateway-system describe gateway tunnel-gateway
curl -fsS https://chat.akibaha.shop/ready
```

Argo CD의 Synced/Healthy, PVC의 Bound,
HTTPRoute의 Accepted/ResolvedRefs 및 Gateway의 Programmed를 확인한다.
브라우저에서 관리자 계정을 생성하고 로그인한 뒤 `llama3.2:3b` 모델 목록, 대화 응답의 스트리밍,
`/ws/socket.io/` 연결, Pod 재시작 뒤 대화 기록 유지를 확인한다.
회원가입이 비활성화됐는지도 확인한다.

키 파일은 내용을 읽지 않고 존재 여부만 확인할 수 있다.

```bash
kubectl -n open-webui exec deployment/open-webui -- \
  test -s /app/backend/data/.webui_secret_key
```

모델 목록이 비어 있으면 Pod에서 내부 API 연결을 확인한다.

```bash
kubectl -n open-webui exec deployment/open-webui -- python -c \
  'import urllib.request; print(urllib.request.urlopen("http://ollama.ollama.svc.cluster.local:11434/api/tags", timeout=10).read().decode())'
```

NetworkPolicy가 있다면 Open WebUI에서 Ollama의 TCP 11434로, Gateway에서
Open WebUI의 TCP 8080으로 연결할 수 있어야 한다. 롤백 전에 DB 백업을 확보한다.
새 버전의 DB 마이그레이션은 이미지 태그를 되돌리는 것만으로 복구되지 않을 수 있다.

## 참고

- [고정한 릴리스 v0.14.3](https://github.com/open-webui/open-webui/releases/tag/v0.14.3)
- [첫 관리자 생성과 회원가입 처리(v0.14.3)](https://github.com/open-webui/open-webui/blob/v0.14.3/backend/open_webui/routers/auths.py)
- [키 파일 생성 및 재사용(v0.14.3)](https://github.com/open-webui/open-webui/blob/v0.14.3/backend/start.sh)
- [하위 경로 관련 안내](https://docs.openwebui.com/troubleshooting/broken-page-or-replies/)
- [Reverse proxy 요구사항](https://docs.openwebui.com/getting-started/advanced-topics/https/requirements/)
- [백업](https://docs.openwebui.com/tutorials/maintenance/backups/)
