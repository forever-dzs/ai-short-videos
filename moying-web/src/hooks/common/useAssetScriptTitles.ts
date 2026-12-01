import { useQueries, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { getProjects } from "@/api/project";
import { getProjectScripts } from "@/api/script";

export const useAssetScriptTitles = () => {
  const projectsQuery = useQuery({
    queryKey: ["projects", { page: 1, page_size: 100 }],
    queryFn: () => getProjects({ page: 1, page_size: 100 }),
  });
  const scriptQueries = useQueries({
    queries: (projectsQuery.data?.items ?? []).map((project) => ({
      queryKey: ["scripts", project.id],
      queryFn: () => getProjectScripts(project.id),
    })),
  });
  const scriptTitles = useMemo(() => {
    const map = new Map<string, string>();
    scriptQueries.forEach((query) => {
      query.data?.forEach((script) => map.set(script.id, script.title));
    });
    return map;
  }, [scriptQueries]);
  return {
    projects: projectsQuery.data?.items ?? [],
    scriptTitles,
    projectsLoading: projectsQuery.isLoading,
    loading:
      projectsQuery.isLoading ||
      scriptQueries.some((query) => query.isLoading),
  };
};
