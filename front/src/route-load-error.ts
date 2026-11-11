import { ref } from 'vue'

export const routeLoadError = ref(false)

export function setRouteLoadError(): void {
  routeLoadError.value = true
}

export function clearRouteLoadError(): void {
  routeLoadError.value = false
}
