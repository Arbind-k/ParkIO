// The current search and the UI selection have different lifetimes.
// The accepted response stays visible while a new pin is being checked.
const trip = {
  where: {address: "Rogers Arena"},
  chosenLabel: "Rogers Arena",
  privatePin: false,
  userSearched: false,
  pendingFocus: "",
  filters: {},
  driver: null,
  revision: 0,
  data: null,
  lastInput: null,
  previousTime: null,
};
const selection = {active: 0, expanded: -1, showDrive: false};
const options = () => trip.data?.options || [];
const selected = () => options()[selection.active];

export { options, selected, selection, trip };
