# 집에서 운영하는 Kubernetes, Git으로 관리하기

앱을 하나 더 올릴 때마다 배포 설정과 접속 경로를 처음부터 만들지 않도록 구성한 홈랩입니다.
이 저장소에는 Argo CD가 읽는 앱 목록과 공통 인프라 설정을 모았습니다.
식단·일정·문서 앱과 로컬 LLM을 같은 클러스터에 배포하고, 외부 접근과 로그·메트릭 수집까지 연결합니다.

**Kubernetes · Argo CD · Envoy Gateway · Cloudflare Tunnel · Longhorn · Grafana**

[전체 구조](#전체-구조) · [배포 흐름](#git-변경이-배포되기까지) · [설계 선택](#이렇게-구성한-이유) · [운영 기록](#운영하면서-남긴-기록) · [설치 안내](docs/operations.md)

## 전체 구조

![Cloudflare Tunnel에서 Envoy Gateway를 거쳐 앱으로 들어가는 경로와 스토리지·모니터링·시크릿 구성](docs/assets/architecture.svg)

외부 요청은 **Cloudflare → Tunnel → Envoy Gateway → 앱 Service** 순서로 들어옵니다.
Envoy의 트래픽용 Service는 `ClusterIP`로 두고, 도메인과 경로 분기는 Gateway API의 HTTPRoute로 관리합니다.
Open WebUI는 클러스터 내부의 Ollama에 연결합니다.

그림은 저장소에 선언된 구성을 정리한 것으로, 현재 서비스 가용성을 나타내지는 않습니다.
컴포넌트별 파일과 관리 범위는 [아키텍처 설명](docs/architecture.md)에 정리했습니다.

## Git 변경이 배포되기까지

![앱 등록 JSON을 ApplicationSet이 읽어 Application을 생성하고 대상 매니페스트를 클러스터에 동기화하는 흐름](docs/assets/gitops-flow.svg)

앱을 등록하는 입구는 [`apps/*.json`](apps)입니다. ApplicationSet은 각 파일에서 저장소·경로·네임스페이스를 읽어 Application을 만듭니다.
생성된 Application은 대상 매니페스트를 자동 동기화하고, 클러스터에서 직접 바뀐 설정은 `selfHeal`로 Git 선언에 맞춥니다.

예를 들어 식단 앱은 [`apps/diet-app.json`](apps/diet-app.json)이 지정한 **`diet-app-menifest` 저장소의 `deploy/`**를 읽습니다.
앱 등록 정보와 실제 워크로드 설정을 구분해 두어, 이 저장소에서 모든 앱의 매니페스트를 복제하지 않습니다.

## 어떤 서비스를 담았나

아래 주소는 설정된 진입점입니다. Grafana·Argo CD·Jenkins 등 관리 화면은 인증이 필요한 운영 도구입니다.

| 서비스 | 용도와 접속 경로 | 배포 설정 |
| --- | --- | --- |
| Diet App | 식단 앱 · `akibaha.shop/diet-app/` | [앱 등록](apps/diet-app.json) · [PostgreSQL 구성](POSTGRES.md) |
| Schedule | 일정 앱 · `akibaha.shop/plan/` | [배포 안내](docs/schedule.md) |
| Portfolio | BookStack 문서 · `akibaha.shop/portfolio/` | [배포 안내](docs/portfolio.md) |
| Open WebUI + Ollama | 로컬 LLM 채팅 · `chat.akibaha.shop` | [WebUI](docs/open-webui.md) · [모델 서버](docs/ollama.md) |
| Jenkins | CI 도구 · `jenkins.akibaha.shop` | [Helm 구성](docs/jenkins.md) |
| Grafana · Argo CD | 관측과 배포 상태 · `/grafana/`, `/argocd/` | [접근 경로](docs/cloudflare-gateway.md) |

## 이렇게 구성한 이유

| 운영에서 다루는 문제 | 저장소에 반영한 선택 | 감수한 점 |
| --- | --- | --- |
| 앱마다 배포 등록이 반복됨 | JSON 목록과 ApplicationSet 템플릿으로 등록 방식 통일 | 필드 이름과 매니페스트 경로가 맞아야 함 |
| 여러 앱의 외부 진입점이 필요함 | Cloudflare Tunnel과 공통 Envoy Gateway에서 라우팅 | Cloudflare 호스트·origin 설정은 별도 관리 |
| 비밀번호와 토큰을 Git에 둘 수 없음 | AWS Parameter Store → External Secrets → Kubernetes Secret | ESO의 AWS 접근 자격은 별도로 등록해야 함 |
| DB 데이터를 Pod 수명과 분리해야 함 | Longhorn PVC, DB용 StorageClass에 복제본 2개·`Retain` 설정 | 볼륨 복제는 DB 백업을 대신하지 않음 |
| 배포 결과와 장애 원인을 확인해야 함 | Prometheus·Grafana, Alloy·Loki, Alertmanager → Discord | 앱 내부 처리 시간은 별도 계측이 필요함 |
| 모델 실행 자원을 분리해야 함 | Ollama에 `workload: ai` 노드 선택과 toleration 적용 | 대상 노드 가용성과 메모리에 영향받음 |

## 운영하면서 남긴 기록

**Argo CD의 `Synced`만으로 배포 성공을 판단할 수 없었습니다.**
식단 앱이 Git과 동기화되어 있어도 Pod는 `ImagePullBackOff`로 실행되지 않는 사례가 있었습니다.
당시 CI가 갱신하는 경로와 Argo CD가 읽는 경로가 달랐고, 이미지 인증 Secret 참조에도 문제가 있었습니다.
[장애 복구 기록](DIET_APP_RECOVERY.md)에 증상, 원인, 수정과 재검증 절차를 남겼습니다.
이 기록은 당시 구성에 대한 문서이며, 현재 배포 소스는 위의 앱 등록 파일을 기준으로 봅니다.

함께 볼 만한 운영 문서:

- [PostgreSQL과 Longhorn](POSTGRES.md) — 데이터 보존, DB 계정, 백업이 아직 필요한 지점
- [Cloudflare Tunnel 라우팅](docs/cloudflare-gateway.md) — 하위 경로와 내부 Gateway 연결
- [Envoy 메트릭 수집](docs/gateway-metrics.md) — 프록시에서 관찰할 수 있는 범위
- [Discord 알림](docs/discord-alerts.md) — 시크릿 공급과 알림 전달 경로

## 저장소 둘러보기

```text
apps/                앱별 저장소·경로·네임스페이스 등록
argocd/              ApplicationSet, Gateway·ESO·Jenkins Application
gateway-resources/   공통 Gateway와 HTTPRoute, 세션 정책
workloads/           Ollama·Open WebUI Kustomize 리소스
cluster-resources/   모니터링·로깅·스토리지·시크릿 공급 설정
helm-values/         Jenkins Helm values
docs/                구조도, 서비스별 안내, 설치·운영 절차
```

Root Application의 부트스트랩은 별도 Ansible 저장소에서 담당합니다.
`cluster-resources/`를 감시하는 Application 선언도 이 저장소의 `argocd/`에는 포함되어 있지 않습니다.
재현 시 필요한 외부 설정과 점검 명령은 [설치와 운영](docs/operations.md)을 참고해 주세요.
