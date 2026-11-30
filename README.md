# kube53 🤠☁️

**Kubernetes. On Route53.**

Route53 is already the best database AWS offers, as well as a very fine filesystem. Starting today, it runs Kubernetes as well. Because why not.

**[This repo is part of this LinkedIn post](https://www.linkedin.com/posts/yannickvanrooyen_ive-always-chuckled-about-the-meme-that-activity-7503446000922198016--JkW)**

**[We are featured in the lastweekinaws news letter!](https://www.lastweekinaws.com/newsletter/lambda-slowly-becomes-ec2-one-feature-at-a-time/)**

---

> ⚠️ **This is a joke.** kube53 is a for-fun experiment in misusing AWS primitives —
> not a real Kubernetes distribution and not fit for production (or any serious) use.
> It runs real, billable AWS resources and cuts every corner a real control plane
> wouldn't. Enjoy it as a curiosity; don't run anything you care about on it.

## Overview

- **Route53 is etcd.** Every Kubernetes object you `kubectl apply` is serialized and
  stored as **TXT records** in a public hosted zone. The DNS zone *is* the cluster state.
- **A Lambda is the API server.** API Gateway + Lambda speak just enough of the
  Kubernetes REST API that real `kubectl` can `create`, `get`, and `delete` objects.
  Writes land in Route53 as TXT records.
- **Route53 health checks + Lambda are the controller manager.** A
  Route53 health check pings the API, which invokes the reconciler Lambda. An `is_reconciling` Route53 record keeps runs from overlapping. It reads desired state out of Route53 and reconciles real AWS resources.
- **ECS/Fargate + ALB are the kubelet + kube-proxy.** Pods are tasks, Services get an
  ECS service behind a load balancer, Ingress gets an ALB, CronJobs get EventBridge
  Scheduler + `RunTask`.

```
kubectl ──HTTPS──▶ API Gateway ──▶ apiserver Lambda ──▶ Route53 TXT records (etcd)
                                                              │
                       R53 health check ─▶ API GW ─▶ apiserver ─▶ reconciler Lambda
                                                              │
                                          ┌───────────────────┼────────────────────┐
                                          ▼                   ▼                     ▼
                                     ECS cluster         ALB + TG            EventBridge
                                     + services        (Ingress/Svc)      Scheduler (CronJob)
```

## Supported "Kubernetes"

| Kubernetes kind | kube53 realization |
|---|---|
| `Namespace`     | a label prefix on TXT record names |
| `Pod` (`v1`, read-only) | synthesized from live ECS tasks so `kubectl get pods` works |
| `Deployment` (`apps/v1`) | the workload spec (image, replicas, port) for a Service |
| `Service` (`v1`) | ECS service (from the matching Deployment) + ALB target group + listener |
| `Ingress` (`networking.k8s.io/v1`) | ALB + host/path listener rules |
| `CronJob` (`batch/v1`) | EventBridge Scheduler schedule → ECS `RunTask` |
| the "cluster" itself | the ECS cluster (created by the reconciler, **not** OpenTofu) |

## Repo layout

```
.
├── infrastructure/
│   ├── main.tf              # root: wires VPC + zone + ACM + kube53 module
│   ├── variables.tf         # region (default eu-west-1), domain, cidr, etc.
│   ├── outputs.tf           # NS records to delegate, api endpoint, kubeconfig hint
│   ├── versions.tf
│   ├── vpc.tf               # 3-tier VPC, single NAT GW
│   ├── dns.tf               # public hosted zone + ACM (DNS validated)
│   └── modules/
│       └── kube53/          # control plane + reconciler
├── src/                     # Lambda source (apiserver + reconciler)
│   ├── apiserver/
│   └── reconciler/
├── examples/                # sample kubectl manifests
└── scripts/                 # kubeconfig generation, helpers
```

## Order of operations

1. `tofu -chdir=infrastructure apply -target=aws_route53_zone.kube53`
   — create the zone first so you can delegate it.
2. Delegate: create the `NS` records in the **parent** `example.com` zone using
   the `zone_ns_records` output.
3. `tofu -chdir=infrastructure apply` — everything else, including ACM
   (DNS validation now resolves through the delegated zone).
4. `./scripts/gen-kubeconfig.sh > kube53.kubeconfig`
5. `kubectl --kubeconfig kube53.kubeconfig apply -f examples/service.yaml`

> ⚠️ This provisions real, billable AWS resources (ALB, Fargate, NAT GW). Tear it down
> with `tofu destroy` when you're finished.

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for how the system works.
