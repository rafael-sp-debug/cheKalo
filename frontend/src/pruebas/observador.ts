import { vi } from "vitest";

const estado = { porDefecto: true, elementos: new Map<Element, FakeObservador>() };

function entrada(el: Element, visible: boolean): IntersectionObserverEntry {
  const caja = el.getBoundingClientRect();
  return {
    target: el, isIntersecting: visible, intersectionRatio: visible ? 1 : 0, time: 0,
    boundingClientRect: caja, intersectionRect: visible ? caja : new DOMRect(), rootBounds: null,
  };
}

class FakeObservador implements IntersectionObserver {
  readonly root = null;
  readonly rootMargin = "0px";
  readonly scrollMargin = "0px";
  readonly thresholds = [0];
  constructor(readonly alCambiar: IntersectionObserverCallback) {}
  observe(el: Element) {
    estado.elementos.set(el, this);
    // Asíncrono, como el real: el elemento ya está montado cuando llega el aviso.
    queueMicrotask(() => {
      if (estado.elementos.get(el) === this) this.alCambiar([entrada(el, estado.porDefecto)], this);
    });
  }
  unobserve(el: Element) { estado.elementos.delete(el); }
  disconnect() {
    for (const [el, o] of estado.elementos) if (o === this) estado.elementos.delete(el);
  }
  takeRecords(): IntersectionObserverEntry[] { return []; }
}

export function instalarObservador() {
  estado.porDefecto = true;
  estado.elementos.clear();
  vi.stubGlobal("IntersectionObserver", FakeObservador);
}

/** Visibilidad que se asigna a los elementos que se observen a partir de ahora. */
export function fijarVisibilidadPorDefecto(visible: boolean) {
  estado.porDefecto = visible;
}

/** Cambia la visibilidad de un elemento ya observado (llamar dentro de `act`). */
export function fijarVisible(el: Element, visible: boolean) {
  const o = estado.elementos.get(el);
  if (!o) throw new Error("El elemento no está siendo observado");
  o.alCambiar([entrada(el, visible)], o);
}
