import { redirect } from "next/navigation";

import { ApiError, apiGet } from "@/lib/api";
import type { Staff } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function Home() {
  try {
    await apiGet<Staff>("/auth/me");
  } catch (error) {
    if (error instanceof ApiError && error.isUnauthorized) redirect("/login");
    throw error;
  }
  redirect("/patients");
}
