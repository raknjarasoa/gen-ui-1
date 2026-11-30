import { ApplicationConfig, Injector, inject, provideBrowserGlobalErrorListeners } from '@angular/core';
import { provideA2Ui, provideMarkdownRenderer } from '@a2ui/angular/v0_9';
import { createPnlCatalog } from '@genui/web-genui';
import { AgentService } from './agent.service';

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    provideMarkdownRenderer(), // the basic Text component renders markdown
    // The A2UI renderer only knows the components of this catalog: the agent cannot render anything else.
    provideA2Ui(() => {
      const injector = inject(Injector); // AgentService needs the renderer: resolve it lazily to avoid a cycle
      return {
        catalogs: [createPnlCatalog()],
        actionHandler: (action) =>
          injector.get(AgentService).sendAction({ name: action.name, context: action.context }),
      };
    }),
  ],
};
