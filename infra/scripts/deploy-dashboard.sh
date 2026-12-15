#!/usr/bin/env bash
# Dashboard 배포 스크립트
# 사용법:
#   ./infra/scripts/deploy-dashboard.sh             # 현재 커밋 기준 배포
#   ./infra/scripts/deploy-dashboard.sh --bump patch  # patch 버전 bump 후 배포 (major|minor|patch)
#   ./infra/scripts/deploy-dashboard.sh --no-tag      # git tag 생략
#   ./infra/scripts/deploy-dashboard.sh --dry-run     # 빌드·검증만, 업로드 건너뜀
#
# 요구사항:
#   - AWS_PROFILE=<your-aws-profile>
#   - AWS_REGION=ap-northeast-2
#   - DASHBOARD_BUCKET / CF_DISTRIBUTION_ID / CF_DOMAIN (CDK DemoDashboard 출력값)
#   - working tree clean (uncommitted 변경 없어야 tag 찍을 수 있음)
set -Eeuo pipefail

# ── 설정 ──────────────────────────────────────────────────────────────
: "${AWS_PROFILE:?AWS_PROFILE required (aws sso login profile)}"
: "${AWS_REGION:=ap-northeast-2}"
export AWS_PROFILE AWS_REGION

# CDK `DemoDashboard` 스택 출력값으로 채운다:
#   DashboardBucketName / DistributionId / DistributionDomainName
: "${DASHBOARD_BUCKET:?DASHBOARD_BUCKET required (e.g. demo-dashboard-<account>-<region>)}"
: "${CF_DISTRIBUTION_ID:?CF_DISTRIBUTION_ID required}"
: "${CF_DOMAIN:?CF_DOMAIN required (e.g. https://xxxx.cloudfront.net)}"
BUCKET="$DASHBOARD_BUCKET"
DISTRIBUTION_ID="$CF_DISTRIBUTION_ID"

# ── 경로 ──────────────────────────────────────────────────────────────
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DASHBOARD="$REPO_ROOT/dashboard"
PKG_JSON="$DASHBOARD/package.json"

# ── 플래그 파싱 ──────────────────────────────────────────────────────
BUMP=""
NO_TAG=0
DRY_RUN=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --bump)    BUMP="$2"; shift 2;;
    --no-tag)  NO_TAG=1; shift;;
    --dry-run) DRY_RUN=1; shift;;
    -h|--help)
      sed -n '1,15p' "$0"; exit 0;;
    *) echo "Unknown flag: $1" >&2; exit 2;;
  esac
done

cd "$DASHBOARD"

# ── 1. 버전 bump (선택) ──────────────────────────────────────────────
if [[ -n "$BUMP" ]]; then
  case "$BUMP" in major|minor|patch) ;; *) echo "bump must be major|minor|patch"; exit 2;; esac
  OLD_VER=$(python3 -c "import json; print(json.load(open('$PKG_JSON'))['version'])")
  NEW_VER=$(python3 -c "
import json
v=json.load(open('$PKG_JSON'))['version']
a,b,c=[int(x) for x in v.split('.')]
kind='$BUMP'
if kind=='major': a,b,c=a+1,0,0
elif kind=='minor': b,c=b+1,0
else: c+=1
print(f'{a}.{b}.{c}')
")
  python3 -c "
import json
p=json.load(open('$PKG_JSON'))
p['version']='$NEW_VER'
json.dump(p, open('$PKG_JSON','w'), indent=2, ensure_ascii=False)
open('$PKG_JSON','a').write('\n')
"
  echo "▸ version bumped: $OLD_VER → $NEW_VER"

  cd "$REPO_ROOT"
  git add "$PKG_JSON"
  git commit -m "chore(dashboard): bump to v$NEW_VER"
  cd "$DASHBOARD"
fi

VERSION=$(python3 -c "import json; print(json.load(open('$PKG_JSON'))['version'])")
GIT_SHA=$(cd "$REPO_ROOT" && git rev-parse --short=7 HEAD)
TAG="dashboard-v$VERSION"

echo "▸ deploying v$VERSION ($GIT_SHA)"

# ── 2. 빌드 ───────────────────────────────────────────────────────────
echo "▸ npm run build"
npm run build >/dev/null 2>&1
# 빌드 결과물에 버전 주입 검증
MAIN_JS=$(grep -oE '/assets/index-[^"]*\.js' dist/index.html | grep -v "\.map" | head -1)
if ! grep -q "\"$VERSION\"" "dist$MAIN_JS"; then
  echo "✗ build artifact does not contain version $VERSION" >&2
  exit 1
fi
if ! grep -q "\"$GIT_SHA\"" "dist$MAIN_JS"; then
  echo "✗ build artifact does not contain sha $GIT_SHA" >&2
  exit 1
fi
echo "▸ build verified: v${VERSION}·${GIT_SHA} injected into $MAIN_JS"

if [[ "$DRY_RUN" == "1" ]]; then
  echo "▸ DRY RUN — skipping upload / invalidation / tag / push"
  exit 0
fi

# ── 3. S3 sync ────────────────────────────────────────────────────────
echo "▸ uploading assets (immutable cache)"
aws s3 sync dist/ "s3://$BUCKET/" \
  --exclude "index.html" \
  --exclude "assets/prerecorded/*" \
  --cache-control "public, max-age=31536000, immutable" \
  --no-progress

echo "▸ uploading index.html (no-cache)"
aws s3 cp dist/index.html "s3://$BUCKET/index.html" \
  --cache-control "no-cache, no-store, must-revalidate" \
  --content-type "text/html; charset=utf-8" \
  --no-progress

# ── 4. CloudFront invalidation ───────────────────────────────────────
echo "▸ cloudfront invalidation"
INV_ID=$(aws cloudfront create-invalidation \
  --distribution-id "$DISTRIBUTION_ID" \
  --paths "/index.html" "/assets/*" \
  --query 'Invalidation.Id' --output text)
echo "  invalidation: $INV_ID"

# ── 5. git tag + push (선택) ──────────────────────────────────────────
if [[ "$NO_TAG" == "0" ]]; then
  cd "$REPO_ROOT"
  if git rev-parse "$TAG" >/dev/null 2>&1; then
    echo "▸ tag $TAG already exists, skipping"
  else
    git tag -a "$TAG" -m "Dashboard v$VERSION ($GIT_SHA)"
    echo "▸ tagged $TAG"
  fi
  CURRENT_BRANCH=$(git rev-parse --abbrev-ref HEAD)
  echo "▸ pushing $CURRENT_BRANCH + $TAG"
  git push origin "$CURRENT_BRANCH" "$TAG"
fi

echo
echo "✓ deployed v${VERSION}·${GIT_SHA}"
echo "  URL: $CF_DOMAIN"
echo "  invalidation: $INV_ID (check: aws cloudfront get-invalidation --distribution-id $DISTRIBUTION_ID --id $INV_ID)"
