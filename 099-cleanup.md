# Cleanup

Tear down everything the workshop created. Run this when you are done.

There are two paths:

- **[Delete the cluster](#path-a-delete-the-cluster).** The fastest one, and the right one if the Kind cluster exists only for this workshop.
- **[Keep the cluster, remove the workshop](#path-b-keep-the-cluster-remove-the-workshop).** Removes each component in reverse install order.

Both end with [Clean Up Your Laptop](#clean-up-your-laptop).

[010](010-mcp-server-obo.md), [013](013-before-and-after.md), [014](014-authorize-on-identity.md), [020](020-model-obo.md), and [030](030-egress-policy-obo.md) each have their own Cleanup section, which removes only that lab's objects and keeps the baseline.

## Path A: Delete the Cluster

Stop every port-forward, then:

```bash
kind delete cluster --name kagent-obo
```

That removes every namespace, Secret, and Helm release the workshop created, because they all lived in that cluster. Continue with [Clean Up Your Laptop](#clean-up-your-laptop).

## Path B: Keep the Cluster, Remove the Workshop

Check the context first. Every command below deletes from the current one:

```bash
kubectl config current-context
```

Expected: `kind-kagent-obo`.

### 1. Remove the Agents and OBO Objects

Delete these while the kagent controller still runs:

```bash
kubectl delete agent obo-mcp obo-model obo-egress obo-authz cmp-shared-key cmp-user-token cmp-obo -n kagent --ignore-not-found
kubectl delete agenttemplate obo-mcp obo-model obo-egress obo-authz cmp-shared-key cmp-user-token cmp-obo -n kagent --ignore-not-found
kubectl delete enterpriseremotemcpserver whoami-obo whoami-authz cmp-obo -n kagent --ignore-not-found
kubectl delete remotemcpserver cmp-shared-key cmp-user-token -n kagent --ignore-not-found
kubectl delete enterprisemodelconfig openai-obo -n kagent --ignore-not-found
kubectl delete enterpriseegresspolicy whoami-api-obo -n kagent --ignore-not-found
```

### 2. Remove the Destination Gateway and whoami

Delete the gateway objects while the agentgateway controller still runs, then the namespace:

```bash
kubectl delete enterpriseagentgatewaypolicy require-obo-token tools-by-group -n obo-demo --ignore-not-found
kubectl delete httproute whoami openai whoami-authz compare -n obo-demo --ignore-not-found
kubectl delete agentgatewaybackend openai whoami-mcp -n obo-demo --ignore-not-found
kubectl delete gateway obo-gateway compare-gateway -n obo-demo --ignore-not-found
kubectl delete namespace obo-demo --ignore-not-found
```

### 3. Uninstall Enterprise agentgateway

```bash
helm uninstall enterprise-agentgateway -n agentgateway-system
helm uninstall enterprise-agentgateway-crds -n agentgateway-system
kubectl delete crd enterpriseagentgatewayrbacpolicies.enterpriseagentgateway.solo.io --ignore-not-found
kubectl delete namespace agentgateway-system --ignore-not-found

kubectl delete -f "https://github.com/kubernetes-sigs/gateway-api/releases/download/${GATEWAY_API_VERSION:-v1.5.1}/standard-install.yaml" --ignore-not-found
```

Helm keeps one CRD when it uninstalls the CRD chart, and says so: `These resources were kept due to the resource policy`. The `kubectl delete crd` line removes it.

> **Skip the last command if anything else in the cluster uses the Gateway API.** It deletes the `Gateway` and `HTTPRoute` CRDs, and every object created from them.

### 4. Uninstall kagent and Substrate

```bash
./kagent uninstall
```

`kagent uninstall` removes the kagent and Substrate releases, their CRDs, the bundled PostgreSQL and its data, and the `ate-system` and `podcertificate-controller-system` namespaces. Removing the CRDs deletes every resource created from them. It leaves the `kagent` namespace.

Remove that namespace, which still holds the OIDC client Secret:

```bash
kubectl delete namespace kagent --ignore-not-found
```

### 5. Remove Keycloak

```bash
kubectl delete namespace keycloak --ignore-not-found
```

### 6. Check What Is Left

```bash
helm list -A
kubectl get namespaces
kubectl get crd
```

Expected: no Helm releases, no workshop CRDs, and none of the namespaces `kagent`, `ate-system`, `podcertificate-controller-system`, `agentgateway-system`, `obo-demo`, or `keycloak`.

## Clean Up Your Laptop

Stop the port-forwards. Then sign out of the CLI, which deletes the stored login:

```bash
./kagent auth logout
```

Remove the `/etc/hosts` line from [002](002-keycloak.md#4-reach-keycloak-from-your-laptop):

```bash
sudo sed -i.bak '/keycloak.keycloak.svc.cluster.local/d' /etc/hosts
```

Remove the working directory and the shell state. Run this from `work/`:

```bash
cd "${WORKSHOP_DIR:?run from the lab terminal}" && rm -rf work

unset ALICE_PASSWORD BOB_PASSWORD OIDC_CLIENT_SECRET KEYCLOAK_ADMIN_PASSWORD
unset KAGENT_LICENSE_KEY AGENTGATEWAY_LICENSE_KEY OPENAI_API_KEY
unset KAGENT_VERSION AGENTGATEWAY_VERSION AGENTGATEWAY_IMAGE GATEWAY_API_VERSION KIND_NODE_IMAGE
unset MODEL SESSION ALICE_SUB WORKSHOP_DIR
unset -f kc_token jwt_claims realm_password
```

`work/` held the `kagent` CLI, the values files, and the realm template. None of them contained a secret: the keys and passwords were only ever in shell variables and in the cluster.

## Next

- [README](README.md) - back to the table of contents
