import { RefreshCw } from "lucide-react";

import { api } from "@/api/client";
import { DataTable } from "@/components/common/DataTable";
import { ErrorAlert, LoadingState } from "@/components/common/FeedbackStates";
import { PageHeader } from "@/components/common/PageHeader";
import { SectionCard } from "@/components/common/SectionCard";
import { StatGrid, StatTile } from "@/components/common/StatTile";
import { Button } from "@/components/ui/button";
import { humanize } from "@/lib/format";
import { useLoad } from "@/lib/useLoad";

export function AdminSystemPage() {
  const { data, loading, error, reload } = useLoad(() => api.admin.system(), [], "Could not load system information.");
  if (loading && !data) return <LoadingState message="Loading system information" />;
  const tables = Object.entries(data?.table_row_counts ?? {}).sort(([a], [b]) => a.localeCompare(b));
  return (
    <div className="space-y-6">
      <PageHeader
        title="System & data"
        description="Database and knowledge base facts. No secrets are shown."
        actions={
          <Button variant="outline" size="sm" className="gap-1.5" onClick={() => void reload()} disabled={loading}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </Button>
        }
      />
      <ErrorAlert message={error} />
      {data && (
        <>
          <StatGrid>
            <StatTile label="Database" value={data.database_dialect} />
            <StatTile label="Schema version" value={<span className="break-all text-heading">{data.schema_version ?? "-"}</span>} />
            <StatTile label="Knowledge documents" value={data.knowledge_document_count} to="/staff/admin/knowledge" />
            <StatTile label="Tables" value={tables.length} />
          </StatGrid>
          <SectionCard title="Rows per table" flush>
            <div className="px-5 pb-5">
              <DataTable caption="Rows per table">
                <thead>
                  <tr>
                    <th scope="col">Table</th>
                    <th scope="col" className="num">Rows</th>
                  </tr>
                </thead>
                <tbody>
                  {tables.map(([name, n]) => (
                    <tr key={name}>
                      <th scope="row">{humanize(name)}</th>
                      <td className="num">{n.toLocaleString("en-IN")}</td>
                    </tr>
                  ))}
                </tbody>
              </DataTable>
            </div>
          </SectionCard>
        </>
      )}
    </div>
  );
}
