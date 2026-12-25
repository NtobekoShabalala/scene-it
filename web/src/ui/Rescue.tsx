// When a screen breaks, people get a way on instead of an empty page.
import { Component, type ReactNode } from "react";
import { Button } from "./Button.tsx";
import { Icon } from "./Icon.tsx";
import styles from "./Rescue.module.css";

export class Rescue extends Component<{ children: ReactNode }, { broken: boolean }> {
  state = { broken: false };

  static getDerivedStateFromError() {
    return { broken: true };
  }

  render() {
    if (!this.state.broken) return this.props.children;
    return (
      <div className="frame">
        <main role="alert" className={`phone room ${styles.rescue}`}>
          <Icon name="alert" size={32} color="var(--amber)" />
          <h1 className="t28">Something broke on this page</h1>
          <p className="body muted">What you saved is safe. Opening SceneIt again usually fixes it.</p>
          <Button onClick={() => window.location.assign("/")}>Open SceneIt again</Button>
        </main>
      </div>
    );
  }
}
