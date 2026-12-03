/**
 * A page of the app: a Vue (one widget) or a Cockpit (many), routed as /vue/:id and /cockpit/:id.
 * Opens the page in the LayoutStore; its toolbar saves a layout version, goes back to an older one, adds widgets
 * (library, wizard) and undoes the agent's last action. Each widget reads the store itself.
 */
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  afterRenderEffect,
  computed,
  effect,
  inject,
  input,
  signal,
  untracked,
} from '@angular/core';
import { ExplainComponent } from './explain.component';
import { LayoutStore } from './layout.store';
import { LibraryComponent } from './library.component';
import { WidgetComponent } from './widget.component';
import { WizardComponent } from './wizard.component';

@Component({
  selector: 'app-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ExplainComponent, LibraryComponent, WidgetComponent, WizardComponent],
  templateUrl: './page.component.html',
  styleUrl: './page.component.css',
})
export class PageComponent {
  /** Route parameter :id, a layout id of app-api (pnl-desk, eqd, stress). */
  readonly id = input.required<string>();
  protected readonly store = inject(LayoutStore);
  /** The previous page stays in the store while this one loads: never draw it under this page's title. */
  protected readonly draft = computed(() => (this.store.draft()?.page.id === this.id() ? this.store.draft() : null));
  protected readonly error = signal('');
  private shown = { page: '', order: [] as string[] };

  constructor() {
    const host = inject(ElementRef<HTMLElement>).nativeElement as HTMLElement;
    // A widget added below the fold (library, wizard, agent) is brought into view, so the user sees it arrive.
    afterRenderEffect(() => {
      const d = this.draft();
      if (!d) return;
      const added = d.order.filter((id) => !this.shown.order.includes(id)).at(-1);
      if (added && this.shown.page === d.page.id) {
        host.querySelector(`[data-widget="${added}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      }
      this.shown = { page: d.page.id, order: d.order };
    });
    effect(() => {
      const id = this.id();
      untracked(() =>
        this.store.open(id).then(
          () => this.error.set(''),
          (e: Error) => this.error.set(e.message),
        ),
      );
    });
  }

  protected async save(form: HTMLFormElement, name: string): Promise<void> {
    await this.store.save(name.trim());
    form.reset();
    form.hidePopover();
  }

  protected revert(version: string): void {
    void this.store.revert(Number(version));
  }
}
