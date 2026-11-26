
const form = document.getElementById("check-form");
const input = document.getElementById("repo-url");
const button = document.getElementById("submit-btn");
const deployButton = document.getElementById("deploy-btn");

const progress = document.getElementById("progress");
const overallPill = document.getElementById("overall-pill");
const summary = document.getElementById("summary");
const logs = document.getElementById("logs");
const components = document.getElementById("components");
const deploymentResult = document.getElementById("deployment-result");

let currentRepository = "";
let checksPassed = false;

function setStage(id, status) {
    const element = document.getElementById(id);

    element.classList.remove("ok", "bad");

    if (status === "PASSED") {
        element.classList.add("ok");
    }

    if (["FAILED", "UNSUPPORTED", "MIXED"].includes(status)) {
        element.classList.add("bad");
    }

    element.querySelector("strong").textContent = status || "WAITING";
}

function showLogs(items) {
    logs.innerHTML = "";

    (items || []).forEach(item => {
        const card = document.createElement("div");
        card.className = "log-card";

        const title = document.createElement("div");
        title.className = "log-title";
        title.textContent = `${item.stage} · ${item.status}`;

        const output = document.createElement("pre");
        output.textContent = item.output || "No output.";

        card.append(title, output);
        logs.append(card);
    });
}

form.addEventListener("submit", async event => {
    event.preventDefault();

    currentRepository = input.value.trim();
    checksPassed = false;
    deployButton.disabled = true;
    deployButton.textContent = "Deploy to Render →";
    deploymentResult.textContent = "Complete repository checks before deployment.";

    button.disabled = true;
    button.textContent = "Analyzing...";

    progress.classList.remove("hidden");
    overallPill.textContent = "RUNNING";

    summary.textContent = "Cloning and scanning repository. This may take several minutes.";

    logs.innerHTML = "";
    components.innerHTML = "";
    document.getElementById("project-type").textContent = "";

    ["stage-repo", "stage-deps", "stage-tests", "stage-build"].forEach(id => {
        setStage(id, "WAITING");
    });

    setStage("stage-repo", "PASSED");

    try {
        const response = await fetch("/api/check", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                repo_url: currentRepository
            })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "Repository analysis failed.");
        }

        overallPill.textContent = data.overall_status;

        document.getElementById("project-type").textContent =
            "Detected: " + data.project_type;

        setStage("stage-deps", data.dependency_status);
        setStage("stage-tests", data.tests_status);
        setStage("stage-build", data.build_status);

        summary.textContent =
            `Overall: ${data.overall_status}. ` +
            `Deployment readiness: ${data.deployment_ready ? "YES" : "NO"}. ` +
            (data.note || "");

        (data.component_results || []).forEach(component => {
            const row = document.createElement("div");
            row.className = "component-row";

            row.textContent =
                `${component.component} | ` +
                `Dependencies: ${component.dependency_status} | ` +
                `Tests: ${component.tests_status} | ` +
                `Build: ${component.build_status}`;

            components.append(row);
        });

        showLogs(data.logs);

        checksPassed = data.overall_status === "PASSED";
        deployButton.disabled = !checksPassed;

        if (checksPassed) {
            deploymentResult.textContent =
                "Checks passed. You can now submit deployment to Render.";
        } else {
            deploymentResult.textContent =
                "Deployment blocked because repository checks did not fully pass.";
        }

    } catch (error) {
        overallPill.textContent = "ERROR";
        summary.textContent = error.message;
    } finally {
        button.disabled = false;
        button.textContent = "Analyze Repository →";
    }
});

deployButton.addEventListener("click", async () => {
    if (!checksPassed || !currentRepository) {
        return;
    }

    deployButton.disabled = true;
    deployButton.textContent = "Submitting...";

    deploymentResult.textContent =
        "Rechecking repository and submitting services to Render...";

    try {
        const response = await fetch("/api/deploy", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                repo_url: currentRepository
            })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || data.message || "Deployment failed.");
        }

        deploymentResult.textContent = data.message || data.status;

        (data.deployments || []).forEach(item => {
            const card = document.createElement("div");
            card.className = "component-row";

            const service = item.service || {};
            const details = service.service || service;
            const serviceName = details.name || item.component;
            const serviceId = details.id || "Not returned";
            const serviceUrl =
                details.serviceDetails?.url ||
                details.url ||
                "Check Render dashboard";

            card.textContent =
                `${item.type}: ${serviceName} | ID: ${serviceId} | URL: ${serviceUrl}`;

            deploymentResult.append(card);

            if (item.configuration_warning) {
                const warning = document.createElement("p");
                warning.textContent = item.configuration_warning;
                deploymentResult.append(warning);
            }
        });

        deployButton.textContent = "Submission complete";

    } catch (error) {
        deploymentResult.textContent = error.message;
        deployButton.disabled = false;
        deployButton.textContent = "Retry deployment →";
    }
});
