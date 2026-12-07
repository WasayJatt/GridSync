# Team workflow

1. Clone the central repository.
2. Pull the latest `main`.
3. Create a branch named `feature/<module-or-task>`.
4. Implement and test your module.
5. Commit focused changes.
6. Push the branch and open a pull request.
7. Request review from teammates whose interfaces are affected.
8. Merge only after tests pass.

Do not commit `.venv`, `node_modules`, `.env` secrets, local SQLite files or temporary data.
