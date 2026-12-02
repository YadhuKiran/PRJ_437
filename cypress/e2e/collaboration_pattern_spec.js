/// <reference types="cypress" />
// E2E tests for collaboration and pattern analysis
describe('Collaboration E2E', () => {
  beforeEach(() => {
    // sign in as handler
    cy.login('handler', 'Handler123!');
    cy.visit(`/case-details/${Cypress.env('reportId')}`);
  });

  it('adds a collaboration entry and shows it in the list', () => {
    cy.get('[data-cy=collab-kind]').select('task');
    cy.get('[data-cy=collab-body]').type('Call back at a safe time');
    cy.get('[data-cy=collab-assigned]').type('{selectall}{backspace}');
    cy.get('[data-cy=collab-due]').type('2026-12-15');
    cy.get('[data-cy=add-entry-btn]').click();
    cy.get('[data-cy=collab-entry]').should('have.length', 1);
    cy.get('[data-cy=collab-entry-0]').contains('Call back at a safe time');
  });
});

describe('Pattern Analysis E2E', () => {
  beforeEach(() => {
    cy.login('handler', 'Handler123!');
    cy.visit(`/case-details/${Cypress.env('reportId')}`);
  });

  it('loads pattern analysis without narrative leakage', () => {
    cy.get('[data-cy=pattern-analysis-btn]').click();
    cy.get('[data-cy=pattern-explanation]').should('exist');
    cy.get('[data-cy=pattern-indicator]').should('exist');
    // ensure no case ID or narrative text appears
    cy.get('[data-cy=pattern-output]')
      .invoke('text')
      .then((text) => {
        expect(text).not.contains('SR-');
        expect(text).not.contains('Synthetic narrative');
      });
  });
});
