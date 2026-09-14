// static/js/utils.js


export function getElement(...ids) {

    for (const id of ids) {

        const element =
            document.getElementById(id);

        if (element) {
            return element;
        }

    }

    return null;
}


export function setText(ids, value) {

    const element =
        getElement(...ids);

    if (element) {
        element.textContent = value;
    }

}


export function formatTimeLabel(
    timestamp,
    range
) {

    const date =
        new Date(
            timestamp * 1000
        );


    if (range === "day") {

        return date.toLocaleString(
            [],
            {
                weekday: "short",
                hour: "2-digit",
                minute: "2-digit"
            }
        );

    }


    return date.toLocaleTimeString(
        [],
        {
            hour: "2-digit",
            minute: "2-digit"
        }
    );

}