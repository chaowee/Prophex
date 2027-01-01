import type { GlobalResearchRuntime } from "@/ui/domains/research/research-runtime-contract";
import { useResearchRuntime } from "@/ui/pages/research/use-research-runtime";

/**
 * 外壳级战略研究运行时：与战术通道平等并存。
 * 网关就绪后自动探测并接管运行中的战略研报与数据同步任务，切页或刷新均不丢失进度。
 */
export function useGlobalResearchRuntime({
  gatewayConnected,
}: {
  gatewayConnected: boolean | null;
}): GlobalResearchRuntime {
  return useResearchRuntime({ enabled: gatewayConnected === true });
}
