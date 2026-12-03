import { ApplicationConfig, inject, provideBrowserGlobalErrorListeners } from '@angular/core';
import { provideRouter, withComponentInputBinding } from '@angular/router';
import { InspectorService } from '@genui/web-inspector';
import { PROTOCOL_OBSERVER } from './agent.service';
import { routes } from './app.routes';

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    provideRouter(routes, withComponentInputBinding()), // route params (:id) arrive as component inputs
    // Optional extra: remove this provider (and the panel in app.html) and the app runs without the inspector.
    {
      provide: PROTOCOL_OBSERVER,
      useFactory: () => {
        const inspector = inject(InspectorService);
        return inspector.record.bind(inspector);
      },
    },
  ],
};
