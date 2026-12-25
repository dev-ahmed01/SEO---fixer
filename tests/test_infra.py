from pathlib import Path

import yaml

ROOT=Path(__file__).resolve().parents[1]

def test_manifest_yamls_parse_and_contain_no_committed_kubernetes_secrets():
    folder=ROOT/"k8s"
    files=list(folder.rglob("*.yaml"))
    assert len(files)>=12
    for path in files:
        manifests=list(yaml.safe_load_all(path.read_text(encoding="utf-8")))
        assert manifests, str(path)
        for manifest in manifests:
            assert isinstance(manifest,dict), str(path)
            assert "kind" in manifest and "apiVersion" in manifest, str(path)
            assert manifest["kind"]!="Secret", "Never commit Kubernetes secrets"


def test_kustomize_files_refer_to_existing_paths():
    for path in (ROOT/"k8s").rglob("kustomization.yaml"):
        data=yaml.safe_load(path.read_text(encoding="utf-8"))
        assert data["kind"]=="Kustomization"
        for resource in data.get("resources",[]):
            candidate=(path.parent/resource).resolve()
            assert candidate.exists(), str(candidate)


def test_cloud_worker_is_restricted_and_object_store_is_not_exposed():
    policy=(ROOT/"k8s/base/networkpolicy.yaml").read_text()
    assert "default-deny" in policy
    assert "seo-worker" in policy
    assert "Port-only policies are NOT sufficient SSRF protection" in policy
    config=(ROOT/"k8s/base/configmap.yaml").read_text()
    assert "S3_BUCKET" in config and "GCS_BUCKET" in config
    assert "CREDENTIAL_ENCRYPTION_KEY" not in config
    api=(ROOT/"k8s/base/api.yaml").read_text()
    assert "runAsNonRoot: true" in api
    assert "readOnlyRootFilesystem: true" in api
    web=(ROOT/"k8s/base/web.yaml").read_text()
    assert "readOnlyRootFilesystem: true" in web


def test_no_unreviewed_cms_write_connector_exists():
    connectors=(ROOT/"seo_fixer_service/integrations.py").read_text()
    assert "read_only" in connectors
    assert "products(first: 20)" in connectors
    assert 'client.post(endpoint' in connectors  # POST reads GraphQL and analytics API, not CMS mutations.
    assert "mutation {" not in connectors
