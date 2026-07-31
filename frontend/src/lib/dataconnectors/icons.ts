import awsIcon from '$lib/assets/dataconnector/aws.png';
import azureIcon from '$lib/assets/dataconnector/azure.png';
import confluenceIcon from '$lib/assets/dataconnector/conluence.png';
import gcpIcon from '$lib/assets/dataconnector/gcp.png';
import localIcon from '$lib/assets/dataconnector/local.png';
import webIcon from '$lib/assets/dataconnector/web.png';
import type { DataConnectorCatalogueEntry } from '$lib/types/dataconnector';

const byKey: Record<string, string> = {
  s3: awsIcon,
  azure_datalake: azureIcon,
  confluence: confluenceIcon,
  gcs: gcpIcon,
  local_filesystem: localIcon,
  web: webIcon
};

const byBasename: Record<string, string> = {
  'aws.png': awsIcon,
  'azure.png': azureIcon,
  'conluence.png': confluenceIcon,
  'confluence.png': confluenceIcon,
  'gcp.png': gcpIcon,
  'local.png': localIcon,
  'web.png': webIcon
};

export function resolveCatalogueIcon(
  entry: DataConnectorCatalogueEntry | undefined | null
): string | null {
  if (!entry) return null;
  if (entry.icon) {
    const basename = entry.icon.split('/').pop() ?? '';
    if (byBasename[basename]) return byBasename[basename];
  }
  return byKey[entry.key] ?? null;
}

export function resolveVendorIcon(
  vendor: string,
  catalogue: DataConnectorCatalogueEntry[]
): string | null {
  return resolveCatalogueIcon(catalogue.find((entry) => entry.key === vendor));
}
