import { useState } from "react";

import { PageHeader } from "@/components/common/PageHeader";
import { DepartmentsTab } from "@/features/staff/admin/DepartmentsTab";
import { DoctorsTab } from "@/features/staff/admin/DoctorsTab";
import { cn } from "@/lib/utils";

export function AdminDirectoryPage() {
  const [tab, setTab] = useState<"doctors" | "departments">("doctors");
  return (
    <div className="space-y-5">
      <PageHeader title="Directory" description="Departments, doctor profiles and weekly availability. Changes show to patients immediately." />
      <div role="tablist" aria-label="Directory sections" className="flex gap-1 border-b border-line">
        {(["doctors", "departments"] as const).map((t) => (
          <button
            key={t}
            role="tab"
            type="button"
            aria-selected={tab === t}
            onClick={() => setTab(t)}
            className={cn("-mb-px h-10 cursor-pointer border-b-2 px-4 text-sm font-semibold capitalize", tab === t ? "border-brand-700 text-brand-800" : "border-transparent text-ink-3 hover:text-ink")}
          >
            {t}
          </button>
        ))}
      </div>
      {tab === "doctors" ? <DoctorsTab /> : <DepartmentsTab />}
    </div>
  );
}
