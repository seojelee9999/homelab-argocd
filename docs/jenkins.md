# Jenkins 배포

`argocd/jenkins.yaml`이 공식 Jenkins Helm 차트 `5.17.1`과 이 저장소의
`helm-values/jenkins/values.yaml`을 결합한다. 외부 Git values를 사용하므로
Argo CD 2.6 이상이 필요하다.

- Application 이름 및 namespace: `jenkins`
- 저장소: Longhorn PVC 20Gi
- Controller: CPU 500m / 메모리 1Gi 요청, CPU 2 / 메모리 2Gi 제한
- 빌드: Kubernetes 플러그인이 생성하는 임시 agent Pod에서 실행
- 플러그인: 차트 기본 Kubernetes, Pipeline, Git, Configuration as Code와 GitHub `1.48.0`
- 외부 주소: `https://jenkins.akibaha.shop/`
- GitHub webhook: `https://jenkins.akibaha.shop/github-webhook/`

## 배포 및 접속

변경사항을 `main`에 반영하면 `argocd/`를 감시하는 Root Application이
Jenkins Application을 등록하고 자동 sync한다. 별도 `helm install`은 필요 없다.
클러스터에 `longhorn` StorageClass와 볼륨을 생성할 여유 공간이 필요하다.

```bash
kubectl -n argocd get application jenkins
kubectl -n jenkins get pods,pvc,svc
kubectl -n jenkins rollout status statefulset/jenkins --timeout=600s
kubectl -n jenkins port-forward svc/jenkins 8080:8080
```

Cloudflare 설정 전에는 `http://localhost:8080`에서 확인할 수 있다.
외부 연결 준비 후 `https://jenkins.akibaha.shop/`에 사용자 `admin`으로 로그인한다.
초기 비밀번호는 별도 터미널에서 조회한다.

```bash
kubectl -n jenkins get secret jenkins \
  -o jsonpath='{.data.jenkins-admin-password}' | base64 --decode; echo
```

관리자 비밀번호는 차트가 생성하며 Git에 저장하지 않는다. Helm의 무작위
비밀번호 재생성 때문에 Argo CD가 반복해서 Secret을 변경하지 않도록
Application의 `ignoreDifferences`와 `RespectIgnoreDifferences=true`로
기존 `jenkins` Secret의 데이터를 유지한다. 따라서 이후 values에서 관리자
계정을 수정해도 기존 Secret에는 적용되지 않는다. 계정 변경 시 이 설정과
Secret, Jenkins Configuration as Code 설정을 함께 검토한다.

## 설정 변경

일반 설정은 `helm-values/jenkins/values.yaml`에서 수정하고,
차트 업그레이드는 `argocd/jenkins.yaml`의 `targetRevision`을 변경한다.
차트 업그레이드 시 기본 Jenkins 이미지와 플러그인 버전도 함께 바뀐다.
사용자 정의 agent 도구와 빌드 파이프라인은 작업에 맞게 추가한다.

## Gateway와 Cloudflare Tunnel

`gateway-resources/gateway.yaml`의 `jenkins` HTTP listener는
`jenkins` namespace의 Route만 허용한다.
`gateway-resources/jenkins-route.yaml`은 `/` 전체를 `jenkins/jenkins:8080`으로
경로 변경 없이 전달한다. `/github-webhook/`도 같은 Route를 사용한다.
이 두 파일은 기존 `gateway-routes` Application이 배포한다. Jenkins namespace가
생성되기 전에 Route가 먼저 적용되면 해당 Application은 설정된 retry로 재시도한다.

Cloudflare의 기존 원격 관리 Tunnel에는 아래 설정을 별도로 등록한다.

1. 공개 호스트: `jenkins.akibaha.shop`, 경로 제한 없음.
2. Service URL: 기존 `akibaha.shop`과 같은 Envoy Service의 HTTP 80 주소.
3. HTTP Host Header: 비워서 원래 호스트를 유지하거나 `jenkins.akibaha.shop` 지정.
4. DNS가 해당 Tunnel로 연결되고 HTTPS 인증서가 준비됐는지 확인.

Envoy Service 조회:

```bash
kubectl -n envoy-gateway-system get svc \
  -l gateway.envoyproxy.io/owning-gateway-namespace=gateway-system,gateway.envoyproxy.io/owning-gateway-name=tunnel-gateway
```

예를 들어 Service 이름이 `envoy-example`이면 origin은
`http://envoy-example.envoy-gateway-system.svc.cluster.local:80`이다.
TLS는 Cloudflare에서 종료하고 클러스터 내부에서는 HTTP로 전달한다.
HTTPRoute가 `X-Forwarded-Proto: https`를 설정하며, Jenkins의 공개 URL은
values의 `controller.jenkinsUrl`에서 관리한다.

## GitHub webhook

GitHub 플러그인 설치만으로 빌드 Job이나 저장소 webhook이 자동 생성되지는 않는다.

1. Jenkins에 대상 Git 저장소를 사용하는 Pipeline Job을 생성한다.
   private 저장소라면 Jenkins Credentials도 등록한다.
2. Job의 Build Triggers에서 `GitHub hook trigger for GITScm polling`을 활성화한다.
   Declarative Pipeline에서는 `triggers { githubPush() }`로 설정할 수도 있다.
   Jenkinsfile의 트리거는 Pipeline이 한 번 실행되어 설정이 반영된 뒤 동작한다.
3. GitHub 저장소의 Settings → Webhooks → Add webhook에서 다음을 설정한다.
   - Payload URL: `https://jenkins.akibaha.shop/github-webhook/` (마지막 `/` 포함)
   - Content type: `application/json`
   - 이벤트: Push
   - Secret을 사용하면 Jenkins GitHub 플러그인의 shared secret과 동일하게 설정한다.
     실제 값은 Git에 저장하지 않는다.
4. GitHub Recent Deliveries에서 ping과 push가 2xx 응답을 받고,
   push 시 해당 Jenkins Job이 실행되는지 확인한다.

Cloudflare Access로 로그인 보호를 적용하는 경우 GitHub webhook 요청이
대화형 로그인 화면에 막히지 않도록 `/github-webhook/` 경로의 정책을 별도로 설정한다.

```bash
kubectl -n gateway-system describe gateway tunnel-gateway
kubectl -n jenkins describe httproute jenkins
curl -I https://jenkins.akibaha.shop/login
```

Gateway와 Route의 `Accepted`, `ResolvedRefs`, Gateway의 `Programmed` 상태를
확인한다. webhook은 GitHub에서 실제 POST를 보내 검증한다.

참고: [Jenkins Helm 차트](https://github.com/jenkinsci/helm-charts/tree/main/charts/jenkins),
[Argo CD 외부 values 연결](https://argo-cd.readthedocs.io/en/stable/user-guide/multiple_sources/),
[GitHub 플러그인 및 webhook](https://plugins.jenkins.io/github/).
