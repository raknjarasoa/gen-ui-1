/**
 * The widget wizard: type › source › customisation. Creates a widget, or modifies one (reopened pre-filled with
 * wizardFromConfig). Opened by the widget's "Modifier", the page's "Créer", or the agent (store.wizard).
 * It only fills a WizardModel: configFromWizard turns it into the saved config, the same code the agent uses.
 */
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  computed,
  effect,
  inject,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import {
  configFromWizard,
  defaultTitle,
  keepTitle,
  wizardFromConfig,
  type ChartType,
  type Dimension,
  type Measure,
  type WizardModel,
} from '@genui/web-widgets';
import { api } from './api';
import { LayoutStore } from './layout.store';

/** GET /api/semantic-layer: the allowed values, from the backend (the wizard hard-codes none of them). */
interface SemanticLayer {
  first_seance: string;
  last_seance: string;
  dimensions: { name: Dimension; label: string }[];
  measures: { name: Measure; label: string }[];
  values: Partial<Record<Dimension, string[]>>;
}

const EMPTY: WizardModel = {
  type: 'chart',
  datasource: 'pnl',
  measures: ['pnl_daily'],
  groupBy: ['desk'],
  filters: {},
};
export const STEPS = ['Type', 'Source', 'Personnalisation'];
export const CHART_TYPES: { type: ChartType; label: string }[] = [
  { type: 'column', label: 'Colonnes' },
  { type: 'bar', label: 'Barres' },
  { type: 'line', label: 'Ligne' },
  { type: 'pie', label: 'Camembert' },
];

@Component({
  selector: 'app-wizard',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './wizard.component.html',
  styleUrl: './wizard.component.css',
})
export class WizardComponent {
  protected readonly store = inject(LayoutStore);
  protected readonly steps = STEPS;
  protected readonly chartTypes = CHART_TYPES;
  protected readonly step = signal(0);
  protected readonly model = signal<WizardModel>(EMPTY);
  protected readonly layer = signal<SemanticLayer | null>(null);
  protected readonly editing = computed(() => this.store.wizard()?.id);
  protected readonly placeholder = computed(() => defaultTitle(this.model()));
  protected readonly valid = computed(() => this.model().measures.length > 0 && this.model().groupBy.length > 0);
  private readonly dialog = viewChild.required<ElementRef<HTMLDialogElement>>('dialog');

  constructor() {
    api<SemanticLayer>('/semantic-layer').then((layer) => this.layer.set(layer));
    effect(() => {
      const request = this.store.wizard();
      if (!request) return;
      untracked(() => {
        const config = request.id ? this.store.draft()?.widgets[request.id]?.config : undefined;
        this.model.set(request.model ?? (config ? wizardFromConfig(config) : EMPTY));
        this.step.set(0);
        this.dialog().nativeElement.showModal();
      });
    });
  }

  protected set(change: Partial<WizardModel>): void {
    this.model.update((m) => ({ ...m, ...change }));
  }

  protected has(list: 'measures' | 'groupBy', value: string): boolean {
    return (this.model()[list] as string[]).includes(value);
  }

  /** Measures and dimensions keep the semantic layer's order: business_line › desk › book › trader › instrument. */
  protected toggle(list: 'measures' | 'groupBy', value: string): void {
    const all = (list === 'measures' ? this.layer()?.measures : this.layer()?.dimensions)?.map((x) => x.name) ?? [];
    const on = this.has(list, value);
    this.set({ [list]: all.filter((x) => (x === value ? !on : this.has(list, x))) });
  }

  protected filtered(dim: Dimension, value: string): boolean {
    return this.model().filters[dim]?.includes(value) ?? false;
  }

  protected toggleFilter(dim: Dimension, value: string): void {
    const current = this.model().filters[dim] ?? [];
    const next = current.includes(value) ? current.filter((v) => v !== value) : [...current, value];
    const { [dim]: _, ...others } = this.model().filters;
    this.set({ filters: next.length ? { ...others, [dim]: next } : others });
  }

  protected finish(): void {
    let model: WizardModel = {
      ...this.model(),
      chartType: this.model().type === 'chart' ? this.model().chartType : null,
    };
    const id = this.editing();
    const current = id ? this.store.draft()?.widgets[id]?.config : undefined;
    if (current) {
      model = keepTitle(wizardFromConfig(current), model);
      this.store.edit(current.id, {
        id: current.id,
        ...configFromWizard(model, current.visual.presentation, current.visual.display),
      });
    } else {
      this.store.add(configFromWizard(model, {}, model.type === 'chart' ? 'chart' : 'grid'));
    }
    this.dialog().nativeElement.close();
  }
}
