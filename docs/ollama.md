# Dify용 Ollama / Llama 배포

`apps/ollama.json`을 기존 `homelab-apps` ApplicationSet이 읽고, 같은 저장소의
`workloads/ollama`를 `ollama` namespace에 배포한다. Namespace는 기존
`CreateNamespace=true` 설정으로 생성한다. Git에 반영하면 자동 sync된다.

## 현재 가정과 배포 전 확인

- 배치 대상은 `worker-03`이다. 실제 노드 IP와 테인트는 원격 연결 실패로
  확인하지 못했다.
- 모델과 GPU 사양이 지정되지 않아 `llama3.2:3b`, CPU 실행을 기본으로 작성했다.
  Ollama 이미지는 `0.40.26`으로 고정했다.
- `longhorn` StorageClass와 해당 노드에 볼륨을 연결할 수 있는 Longhorn 구성이 필요하다.
  이 저장소의 Longhorn YAML 존재만으로 설치 여부를 보장하지 않는다.
- 메모리 request 3Gi / limit 6Gi, CPU request 500m / limit 2다.
  `worker-03`의 여유 자원을 확인하고 조정한다. 단일 replica의 Recreate
  방식이므로 교체 중에는 모델 API가 일시 중단된다.

클러스터에 연결된 셸에서 먼저 실행한다.

```bash
kubectl get nodes -o wide
kubectl get node worker-03 -o jsonpath='{.status.addresses}{"\n"}{.spec.taints}{"\n"}{.status.allocatable}{"\n"}'
kubectl describe node worker-03
kubectl get storageclass longhorn
kubectl -n longhorn-system get pods -o wide
```

`deployment.yaml`의 `affinity.nodeAffinity...matchFields[].values`에
`worker-03`을 지정했다. `metadata.name`을 사용하므로 별도 노드 라벨 등록은
필요하지 않으며, 스케줄러를 통해 해당 노드에만 배치한다.

현재 `tolerations`는 비워 두었다. `worker-03`에 워크로드용 테인트가 있다면
확인한 key/value/effect를 명시해 추가한다. 노드의
테인트를 제거할 필요는 없다. 예를 들어 실제 테인트가
`dedicated=llm:NoSchedule`이면 다음을 추가한다.

```yaml
tolerations:
  - key: dedicated
    operator: Equal
    value: llm
    effect: NoSchedule
```

Longhorn의 CSI/engine 컴포넌트도 테인트된 노드에서 실행 가능한지 확인한다.
Pod가 `Pending`이면 `kubectl -n ollama describe pod <pod-name>`의 이벤트에서
테인트, 자원 부족, PVC 연결 문제를 확인한다.

## 모델 다운로드와 변경

initContainer가 임시 Ollama 서버를 로컬로 시작하고 모델을 PVC에 다운로드한
다음 종료한다. 다운로드에 성공해야 API 서버가 시작되며, 실패하면 initContainer가
재시도한다. 최초 실행 시 모델 레지스트리로 나가는 HTTPS/DNS 연결이 필요하다.
완전한 모델이 캐시에 있으면 재다운로드하지 않는다.

모델 변경은 `kustomization.yaml`의 `configMapGenerator` 안에 있는
`OLLAMA_MODEL`을 수정해 Git에 반영한다. Kustomize가 설정 내용의 해시를
ConfigMap 이름에 붙이고 Deployment 참조를 갱신하므로 설정 변경 시 Pod가
자동 교체된다.

모델을 크게 바꾸면 메모리와 PVC 용량도 함께 조정한다. PVC에는 `Prune=false`를
지정해 일반적인 Argo CD prune에서 모델을 보존한다. Namespace나 PVC를 직접
삭제하는 경우까지 보호하지는 않는다.

GPU 설정은 포함하지 않았다. NVIDIA GPU를 사용하려면 노드 드라이버,
Container Toolkit, Kubernetes device plugin과 `nvidia.com/gpu` allocatable을
확인한 뒤 GPU 리소스 요청 및 필요한 RuntimeClass를 추가한다.

## 배포 및 확인

```bash
kubectl kustomize workloads/ollama
# 변경 파일을 검토한 뒤 commit/push하면 기존 ApplicationSet이 배포한다.
kubectl -n argocd get application ollama
kubectl -n ollama get pvc,pods,svc -o wide
kubectl -n ollama logs deployment/ollama -c pull-model
kubectl -n ollama rollout status deployment/ollama --timeout=900s
kubectl -n ollama exec deployment/ollama -- ollama list
kubectl -n ollama exec deployment/ollama -- ollama run llama3.2:3b '안녕하세요'
```

## Dify 연결

같은 클러스터의 Dify에서 설정 → 모델 공급자 → Ollama 플러그인을 설치하고
모델을 추가한다.

| 항목 | 값 |
| --- | --- |
| 모델명 | `llama3.2:3b` |
| 모델 유형 | LLM / Chat |
| Base URL | `http://ollama.ollama.svc.cluster.local:11434` |
| 컨텍스트 크기 | `4096` |
| 최대 출력 토큰 | `1024` (필요에 따라 조정) |
| API Key | 비워 둠 |

Ollama 공급자의 Base URL에는 `/v1`을 붙이지 않는다. Dify의 plugin daemon 등
실제 모델 요청을 보내는 컴포넌트에서 위 DNS와 포트에 접근할 수 있어야 한다.
별도 NetworkPolicy 또는 Dify SSRF 프록시 설정이 있으면 해당 내부 주소의 접근을 확인한다.

이 Service는 ClusterIP이므로 클러스터 외부의 Docker Dify에서는 위 주소로 직접
연결할 수 없다. 외부 Dify를 사용한다면 접근 경로를 별도로 구성해야 한다.
현재 파일은 인증 없는 API를 공인 주소로 노출하지 않는다.

참고: [Ollama 컨테이너 실행](https://docs.ollama.com/docker),
[Ollama 환경 설정](https://docs.ollama.com/faq),
[Llama 3.2 3B](https://ollama.com/library/llama3.2:3b),
[Dify 공식 Ollama 플러그인](https://github.com/langgenius/dify-official-plugins/tree/main/models/ollama).
