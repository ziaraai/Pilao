"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";

import { NoticeDce } from "@/components/admin/dce-files";
import { NoticeCard } from "@/components/admin/dce-library";
import { AdminTitle, Loaded } from "@/components/admin/ui";
import { Card } from "@/components/ui";
import { useAdmin, useAdminApi } from "@/lib/admin-auth";
import type { AdminDceContents } from "@/lib/types";

/** The DCE of one notice, file by file (ADR-067): to check it, complete it, take a file away. */
export default function AdminNoticeDcePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { reloadNotifications } = useAdmin();
  const dce = useAdminApi<AdminDceContents>(`/admin/dce-library/${id}`);
  return (
    <div className="space-y-6">
      <Link
        className="text-sm font-semibold text-brand-navy underline"
        href="/admin/dce"
      >
        Tous les DCE
      </Link>
      <AdminTitle title="Fichiers du DCE" readOnly={false} />
      <Loaded state={dce}>
        {(d) => (
          <Card
            title={d.status === "done" ? "DCE récupéré" : "DCE à récupérer"}
            color={d.status === "done" ? "green" : "amber"}
            flush
          >
            <NoticeDce
              notice={d.notice}
              onChanged={dce.reload}
              onFinished={reloadNotifications}
              onRemoved={() => {
                reloadNotifications();
                router.push("/admin/dce");
              }}
            >
              <NoticeCard n={d.notice} />
            </NoticeDce>
          </Card>
        )}
      </Loaded>
    </div>
  );
}
