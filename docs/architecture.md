# 아키텍처와 관리 범위

[README로 돌아가기](../README.md)

이 문서는 저장소의 매니페스트를 기준으로 그린 구조를 설명한다.
실제 클러스터의 배포 상태나 외부 저장소의 최신 내용은 확인하지 않았다.

## 요청이 들어오는 경로

![요청 경로와 공통 인프라](assets/architecture.svg)

| 구간 | 구성 | 근거 |
| --- | --- | --- |
| 외부 진입 | Cloudflare에서 TLS 종료, cloudflared가 내부 origin에 연결 | [Tunnel 설정](../cluster-resources/cloudflared.yaml), [연결 안내](cloudflare-gateway.md) |
| 공통 프록시 | `tunnel-gateway`, HTTP listener, Envoy Service `ClusterIP` | [Gateway](../gateway-resources/gateway.yaml) |
| 호스트·경로 분기 | `/diet-app`, `/grafana`, `/argocd`, Jenkins 전용 호스트 | [앱 경로](../gateway-resources/gateway.yaml), [관리 경로](../gateway-resources/admin-routes.yaml), [Jenkins](../gateway-resources/jenkins-route.yaml) |
| 앱 자체 라우팅 | Schedule·Portfolio의 HTTPRoute는 각 앱 저장소 소유 | [Schedule](schedule.md), [Portfolio](portfolio.md) |
| 채팅 → 모델 | WebUI의 `OLLAMA_BASE_URL`이 내부 Ollama Service 참조 | [WebUI 설정](../workloads/open-webui/kustomization.yaml) |
| 모델 배치 | `workload: ai` 노드 선택, taint 허용, 모델 PVC | [Ollama Deployment](../workloads/ollama/deployment.yaml) |

Cloudflare DNS와 공개 호스트의 origin 주소는 대시보드에서 별도로 설정한다.
Gateway만 배포해도 외부 연결이 완성되는 것은 아니다.

## 선언이 클러스터에 반영되는 경로

![GitOps 흐름](assets/gitops-flow.svg)

1. 별도 Ansible playbook이 Argo CD와 `homelab-root`를 준비한다.
2. Root Application이 이 저장소의 `argocd/`를 읽는다.
3. [`homelab-apps` ApplicationSet](../argocd/applicationset.yaml)이 `apps/*.json`마다 Application을 생성한다.
4. 각 Application이 JSON에 지정된 저장소와 경로를 대상 namespace에 동기화한다.

Gateway·ESO·Jenkins의 Application은 `argocd/`에 직접 선언되어 있다.
앱 목록을 통해 생성되는 Application과는 등록 방식이 다르다.
두 방식 모두 자동 sync·prune·self-heal을 사용한다.

| 관리 대상 | 선언 위치 | 이 저장소에서 확인 가능한 범위 |
| --- | --- | --- |
| Root Application·Argo CD 설치 | 별도 Ansible 저장소 | 설치 설명만 포함. bootstrap 파일 없음 |
| 앱 등록·ApplicationSet | `apps/`, `argocd/applicationset.yaml` | 등록 값과 생성 템플릿 |
| Gateway·ESO·Jenkins | `argocd/` | Helm 차트 버전과 동기화 정책 |
| 공통 Gateway·관리 라우트 | `gateway-resources/` | `gateway-routes` Application의 감시 경로 |
| Ollama·Open WebUI | `workloads/` | Kustomize 매니페스트와 앱 등록 |
| Diet·Schedule·Portfolio | 각 앱 저장소 `deploy/` | 이 저장소에는 등록 정보와 운영 안내 |
| 모니터링·로깅·Longhorn 등 | `cluster-resources/` | 리소스 선언. 이 경로를 감시하는 Application 선언은 미포함 |

## 공통 인프라

- **시크릿:** [ClusterSecretStore](../cluster-resources/aws-parameter-store.yaml)가 서울 리전 Parameter Store를 사용한다. ESO가 ExternalSecret에 지정한 값을 Kubernetes Secret으로 공급한다. AWS 접근 키는 별도로 등록한 Secret을 참조한다.
- **메트릭:** [kube-prometheus-stack](../cluster-resources/monitoring.yaml)과 [Envoy PodMonitor](../cluster-resources/envoy-proxy-monitor.yaml)를 구성했다. Prometheus 보존 기간은 7일이다.
- **로그:** [Alloy DaemonSet](../cluster-resources/alloy.yaml)이 각 노드의 Pod 로그를 읽어 [Loki](../cluster-resources/loki.yaml)로 보낸다. Loki는 단일 인스턴스와 Longhorn PVC를 사용한다.
- **알림:** Alertmanager가 Discord 웹훅으로 발생·해결 알림을 보낸다. 웹훅도 [ExternalSecret](../cluster-resources/discord-alerts-secret.yaml)으로 공급한다.
- **저장소:** [DB용 StorageClass](../cluster-resources/longhorn-database.yaml)는 Longhorn 복제본 2개와 `Retain`을 선언한다. DB 서버 이중화나 별도 백업을 의미하지 않는다.

## 재현할 때 남는 작업

클러스터·노드 준비, Root Application 설치, AWS 자격 등록, Cloudflare 호스트 연결은 이 저장소만으로 끝나지 않는다.
실제 배포 후에는 Application의 `Synced / Healthy`, Pod readiness, PVC `Bound`,
ExternalSecret `Ready`, Gateway·Route의 조건과 사용자 경로의 응답을 함께 확인한다.
명령은 [설치와 운영](operations.md) 및 각 서비스 안내에 모았다.
